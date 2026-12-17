# -*- coding: utf-8 -*-
"""Hindsight long-term memory as a QwenPaw memory backend."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import uuid
from collections.abc import Callable
from typing import Any

import aiohttp
from agentscope.message import Msg, TextBlock, ToolResultState
from agentscope.tool import ToolChunk
from hindsight_client import Hindsight
from pydantic import BaseModel
from qwenpaw.memory import (
    NO_RELEVANT_MEMORIES,
    AutoMemorySearchOptions,
    BaseMemoryManager,
    MemoryBackendContext,
)

from .config import HindsightMemoryConfig
from .ledger import SavedMessages
from .prompts import GUIDANCE_EN, GUIDANCE_ZH, UNTRUSTED_NOTICE

try:
    # Internal to QwenPaw, so a release may move it. That must not stop the plugin from loading.
    from qwenpaw.agents.prompt import build_bootstrap_guidance
except ImportError:
    build_bootstrap_guidance = None

logger = logging.getLogger(__name__)

PLUGIN_VERSION = "0.1.0"
USER_AGENT = f"hindsight-qwenpaw/{PLUGIN_VERSION}"
TOOL_POLICY_NAME = "HindsightMemorySearch"
# QwenPaw's default keeps only the first 50 characters of the user's message as the recall query.
MAX_QUERY_CHARS = 800
MAX_OUTPUT_BYTES = 8 * 1024
RETRY_DELAYS = (1.0, 2.0)
# Servers older than this silently replace a document when asked to append to it.
MIN_APPEND_VERSION = (0, 5, 0)
RETAIN_CONTEXT = "conversation between a user and a QwenPaw agent"


class _ServerVersion(BaseModel):
    api_version: str


class HindsightMemoryManager(BaseMemoryManager):
    """Recall before a reply, save completed turns, and expose ``memory_search``."""

    def __init__(self, context: MemoryBackendContext) -> None:
        super().__init__(context=context)
        self._config = HindsightMemoryConfig()
        self._client: Hindsight | None = None
        self._bank_id = ""
        self._saved: SavedMessages | None = None
        self._can_append: bool | None = None

    async def start(self) -> None:
        """Read the Agent's settings. No request is made, so an outage cannot block startup."""
        config = HindsightMemoryConfig.model_validate(dict(self.context.backend_config))
        self._config = config
        if config.is_cloud and not config.api_key:
            logger.warning("Hindsight Cloud needs an API key; memory is disabled")
            return
        self._bank_id = config.bank_id or f"qwenpaw-{self.agent_id}"
        scope = _digest(f"{config.base_url}\x1f{self._bank_id}\x1f{self.agent_id}")
        path = self.context.host_working_dir / "plugin-state" / "memory-hindsight" / f"{scope}.json"
        self._saved = await asyncio.to_thread(SavedMessages, path)
        self._client = Hindsight(
            base_url=config.base_url,
            api_key=config.api_key or None,
            timeout=config.request_timeout,
            user_agent=USER_AGENT,
        )

    async def _close_backend(self) -> bool:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.aclose()
            except Exception as exc:  # pylint: disable=broad-exception-caught
                logger.warning("Hindsight client close failed: %s", _summary(exc))
                return False
        return True

    # -- what the Agent sees ---------------------------------------------------------------

    def get_memory_prompt(self) -> str:
        if self._client is None:
            return ""
        return GUIDANCE_ZH if self.context.language == "zh" else GUIDANCE_EN

    def list_memory_tools(self) -> list[Callable[..., ToolChunk]]:
        if self._client is None:
            return []
        search = self.memory_search
        # Without this tag QwenPaw governs the tool as its local MemorySearch, not as network access.
        setattr(search.__func__, "_qwenpaw_policy_name", TOOL_POLICY_NAME)
        return [search]

    async def memory_search(self, query: str, max_results: int = 10, **kwargs: Any) -> ToolChunk:
        """Search long-term memory of earlier conversations.

        Args:
            query (str): What to look for, as a natural-language question or description.
            max_results (int): Largest number of memories to return.
        """
        del kwargs
        query = (query or "").strip()
        if not query:
            return _chunk("Error: query cannot be empty", ok=False)
        try:  # the model writes this argument, so it may not be a number
            limit = max(1, min(50, int(max_results)))
        except (TypeError, ValueError, OverflowError):
            return _chunk("Error: max_results must be a whole number", ok=False)
        client = self._client
        if client is None:
            return _chunk("Hindsight memory is not configured.", ok=False)
        try:
            response = await client.arecall(
                bank_id=self._bank_id,
                query=query,
                budget=self._config.recall_budget,
                max_tokens=self._config.recall_max_tokens,
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if getattr(exc, "status", None) == 404:  # nothing has been saved to this bank yet
                return _chunk(NO_RELEVANT_MEMORIES)
            logger.warning("Hindsight recall failed: %s", _summary(exc))
            return _chunk("Hindsight memory is temporarily unavailable.", ok=False)
        lines: list[str] = []
        size = 0
        for result in response.results[:limit]:
            when = str(result.mentioned_at or result.occurred_start or "")[:10]
            line = f"- {f'[{when}] ' if when else ''}{result.text}"
            size += len(line.encode("utf-8")) + 1
            if size > MAX_OUTPUT_BYTES:
                break
            lines.append(line)
        if not lines:
            return _chunk(NO_RELEVANT_MEMORIES)
        return _chunk(UNTRUSTED_NOTICE + "\n" + "\n".join(lines))

    # -- automatic recall ------------------------------------------------------------------

    async def get_auto_memory_search_options(self) -> AutoMemorySearchOptions | None:
        if self._client is None or not self._config.auto_recall:
            return None
        return AutoMemorySearchOptions(
            max_results=self._config.max_results,
            estimate_divisor=self.context.token_estimate_divisor,
        )

    @staticmethod
    def _build_query(messages: list[Msg]) -> str:
        for msg in reversed(messages):
            if msg.role == "user":
                text = _message_text(msg)
                if text:
                    return text[:MAX_QUERY_CHARS]
        return ""

    # -- saving completed turns ------------------------------------------------------------

    def get_auto_memory_interval(self) -> int:
        return 1 if self._client is not None and self._config.auto_retain else 0

    async def auto_memory(self, messages: list[Msg], **kwargs: Any) -> str:
        """Append the not-yet-saved user and assistant text to this session's document."""
        client, saved = self._client, self._saved
        # QwenPaw also calls this for /new and /compact, whatever the interval says.
        if client is None or saved is None or not self._config.auto_retain:
            return "Hindsight saving is off."
        turns = [
            message
            for message in self._messages_without_auto_memory_search(messages)
            if message.role in {"user", "assistant"} and message.id not in saved and _message_text(message)
        ]
        if not turns:
            return "Nothing new to save to Hindsight."
        ids = [message.id for message in turns]
        session_id = str(kwargs.get("session_id") or "")
        for delay in (*RETRY_DELAYS, None):
            try:
                await self._retain(client, turns, session_id)
                break
            except Exception as exc:  # pylint: disable=broad-exception-caught
                status = getattr(exc, "status", None)
                if delay is None or (status and 400 <= status < 500 and status != 429):
                    raise RuntimeError(f"Hindsight save failed: {_summary(exc)}") from None
                await asyncio.sleep(delay)
        await asyncio.to_thread(saved.add, ids)
        return f"Saved {len(turns)} message(s) to Hindsight bank '{self._bank_id}'."

    async def _retain(self, client: Hindsight, turns: list[Msg], session_id: str) -> None:
        """Send one batch, appending to the session's document when the server can."""
        if self._can_append is None:
            self._can_append = await self._server_supports_append()
        append = self._can_append and bool(session_id)
        try:
            await self._send(client, turns, session_id, append=append)
        except Exception as exc:
            # A bank that keeps no document text cannot append; save batches separately instead.
            body = str(getattr(exc, "body", ""))
            if not (append and getattr(exc, "status", None) == 400 and "document text storage" in body):
                raise
            self._can_append = False
            await self._send(client, turns, session_id, append=False)

    async def _server_supports_append(self) -> bool:
        # Read /version directly: the client's typed call rejects any server whose feature
        # flags differ from the ones that client release knows about.
        headers = {"User-Agent": USER_AGENT}
        if self._config.api_key:
            headers["Authorization"] = f"Bearer {self._config.api_key}"
        timeout = aiohttp.ClientTimeout(total=self._config.request_timeout)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{self._config.base_url}/version", headers=headers) as response:
                response.raise_for_status()
                server = _ServerVersion.model_validate(await response.json())
        numbers = tuple(int(part) for part in re.findall(r"\d+", server.api_version)[:3])
        return numbers >= MIN_APPEND_VERSION

    async def _send(self, client: Hindsight, turns: list[Msg], session_id: str, *, append: bool) -> None:
        first = turns[0]
        document_id = f"qwenpaw-{self.agent_id}-{_digest(session_id or first.id)}"
        if not append:
            # Each batch is then its own document, so nothing gets overwritten.
            document_id += f"-{_digest(first.id)}"
        content = json.dumps(
            [
                {
                    "role": message.role,
                    "content": _message_text(message),
                    "timestamp": str(message.created_at or ""),
                }
                for message in turns
            ],
            ensure_ascii=False,
        )
        # The same batch always gets the same operation id, so a retried request is stored once.
        operation_id = uuid.uuid5(
            uuid.NAMESPACE_URL,
            "\x1f".join((self._bank_id, document_id, str(append), *(m.id for m in turns))),
        )
        await client.aretain(
            bank_id=self._bank_id,
            content=content,
            document_id=document_id,
            update_mode="append" if append else None,
            context=RETAIN_CONTEXT,
            timestamp=str(first.created_at) if first.created_at else None,
            metadata={"source": "qwenpaw", "agent_id": self.agent_id},
            tags=["source:qwenpaw"],
            retain_async=True,
            operation_id=str(operation_id),
        )


def _message_text(message: Msg) -> str:
    """The text of a message as its author wrote it."""
    text = (message.get_text_content() or "").strip()
    if message.role != "user" or build_bootstrap_guidance is None:
        return text
    # On an Agent's first run QwenPaw writes its setup instructions into the user's own
    # message. They are not something the user said, so they are not searched for or saved.
    for language in ("zh", "en"):
        text = text.removeprefix(build_bootstrap_guidance(language).strip()).lstrip()
    return text


def _digest(value: str) -> str:
    """Keep channel user ids, which session ids can contain, out of document ids."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def _summary(exc: BaseException) -> str:
    """Describe an error without its message, which can echo requests or credentials."""
    status = getattr(exc, "status", None)
    return f"{type(exc).__name__} (HTTP {status})" if status else type(exc).__name__


def _chunk(text: str, *, ok: bool = True) -> ToolChunk:
    return ToolChunk(
        is_last=True,
        state=ToolResultState.SUCCESS if ok else ToolResultState.ERROR,
        content=[TextBlock(type="text", text=text)],
    )
