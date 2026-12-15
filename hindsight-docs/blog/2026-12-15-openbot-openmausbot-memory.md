---
title: "OpenBot and OpenMausBot Agents Can Keep Their Memory in Hindsight"
authors: [benfrank241]
slug: "2026/12/15/openbot-openmausbot-memory"
date: 2026-12-15T12:00
tags: [hindsight, openbot, openmausbot, agent-memory, multi-agent, mcp, integrations]
description: "OpenBot 0.87.0 lets you set Hindsight as an agent's memory, not just an extra tool. And a new OpenMausBot integration gives a team of Bots lasting memory too."
image: /img/blog/openbot-openmausbot-memory.png
hide_table_of_contents: true
---

![An OpenBot agent and an OpenMausBot Bot both keeping their long-term memory in Hindsight](/img/blog/openbot-openmausbot-memory.png)

Two local-first desktop apps run teams of persistent agents on your own machine: [OpenBot](https://openbot.run) and [OpenMausBot](https://github.com/milind-soni/OpenMausBot). Both have the same gap. The agents persist; what they learned often does not.

This covers two changes that close it. In OpenBot 0.87.0 you can now set Hindsight as an agent's memory, so its own `remember` and `search_memories` go to Hindsight instead of OpenBot's built-in store. And OpenMausBot, an open-source Grok Bot alternative, now has a Hindsight integration of its own.

<!-- truncate -->

## TL;DR

- **OpenBot 0.87.0 (Dec 8) adds a per-agent Memory setting:** OpenBot, Off, Hindsight, or Mem0. Pick Hindsight and the agent keeps its memory in your Hindsight Cloud account instead of OpenBot's built-in store.
- **It replaces the built-in memory, it does not add a tool.** The agent's own `openbot.remember` and `openbot.search_memories` map to Hindsight's `retain` and `recall`, in a per-agent bank named `memory-<agentId>`. Each agent signs in to Hindsight for itself.
- **So some built-in memory features turn off.** OpenBot's background memory review stops saving memories for that agent, and OpenBot no longer puts memories into the prompt on its own. The agent recalls on demand. Memories OpenBot already saved stay where they are.
- **Want one bank shared across agents, or `reflect`, or a self-hosted server or a bank you name?** That is still the [Apps-marketplace connection](/blog/2026/11/12/hindsight-openbot-app) from before, and it runs alongside this setting.
- **New: OpenMausBot.** A team of named Bots gets the same Hindsight memory as a skill pack: each Bot its own bank, one shared bank, plus read access to the banks your other AI tools already write. Setup is manual, through a custom MCP server.

## Two apps, two prior posts

We have written about OpenBot twice. [*Your OpenBot Agents Forget Between Threads*](/blog/2026/10/29/openbot-persistent-memory) connected a Hindsight bank over MCP by hand, and [*Hindsight Is Now an App in OpenBot*](/blog/2026/11/12/hindsight-openbot-app) turned that into a one-click App in the marketplace. Both add Hindsight's memory tools *alongside* OpenBot's own, which is powerful and also leaves an agent with two places to write.

The 0.87.0 setting is the other half: instead of giving the agent a second memory, you tell it that Hindsight *is* its memory. This post is that change, plus the brand-new OpenMausBot integration, which takes the skill-pack approach we first shipped for [Grok Bot](/blog/2026/10/09/grok-bot-agent-memory).

## OpenBot: make Hindsight the agent's memory

Each agent in OpenBot now has a **Memory** choice in its settings with four options: **OpenBot** (the built-in store, still the default), **Off**, **Hindsight**, and **Mem0**. Choose **Hindsight** and sign in for that agent, and from then on the agent saves and finds its memories in your Hindsight Cloud account.

<!-- screenshot suggestion: the agent settings Memory dropdown showing OpenBot / Off / Hindsight / Mem0 -->

The part worth understanding is that nothing about how the agent works changes. It still calls its normal memory tools. Under the hood:

| The agent calls | Hindsight runs | In bank |
|---|---|---|
| `openbot.remember` | `retain` | `memory-<agentId>` |
| `openbot.search_memories` | `recall` | `memory-<agentId>` |

The bank id is derived from the agent's id, so each agent gets its own bank, and each agent signs in to Hindsight separately. What an agent retains goes to your own Hindsight Cloud account.

### Setup

1. Update OpenBot to **0.87.0 or later** (if you work on a joined server, it needs the same version).
2. Open an agent's settings and set **Memory** to **Hindsight**. On a joined server, an admin sets this; a member gets a 403.
3. **Sign in** for that agent when prompted. OpenBot runs the browser OAuth flow against Hindsight Cloud; there is no URL or API key to paste.
4. Repeat for each agent that should keep its memory in Hindsight. The choice is per agent.

<!-- screenshot suggestion: the per-agent Hindsight sign-in prompt inside OpenBot -->

## What changes, and what turns off

Because this *replaces* the built-in memory rather than adding to it, be clear-eyed about what you trade:

- **The built-in store goes quiet, but your old memories stay.** OpenBot keeps no new saved memories for an agent whose memory is Hindsight, and the memories it saved before the switch are left in place, neither migrated nor deleted.
- **Only two tools map through.** `openbot.remember` and `openbot.search_memories` work. `openbot.list_memories`, `openbot.set_memory_inclusion` and `openbot.forget_memory` do not, and correcting a memory by its id does not either. To change or remove a single memory, do it in Hindsight; to fix a fact, the agent saves the corrected version fresh.
- **Background memory saving and automatic recall stop.** With the built-in memory, OpenBot reviews a conversation in the background to distill what is worth keeping, and injects the memories it marks essential into the prompt on its own. While Hindsight holds the memory, the review no longer saves memories for that agent, and essential memories are no longer injected. The agent recalls when it decides a past fact would help, rather than having context pushed in for it.
- **This setting is Hindsight Cloud, with a bank you do not pick.** It points at the hosted MCP endpoint and the per-agent `memory-<agentId>` bank. If you want a bank you name, one bank shared across several agents, `reflect`, or a self-hosted server, that is what the [Apps-marketplace connection](/blog/2026/11/12/hindsight-openbot-app) gives you, and it works at the same time as this setting.

That last point is the honest framing for the whole OpenBot story: the Memory setting is the simplest way to move one agent's memory into your Hindsight account, and the App is the way to give a team of agents one shared bank. They are different jobs.

The Apps-marketplace connection lives on OpenBot's Apps page, and each connection has its own agent access and role settings:

![OpenBot's Apps page filtered by "memory", with Hindsight shown as Connected next to Cobrain, Honcho, Mem0, Littlebird and Supermemory](/img/blog/openbot-openmausbot-memory-openbot-apps-connected.png)

![The Hindsight connection in OpenBot: signed in, "All agents" can use it, and the Everyone role set to "Can use" with the options No access, Can use and Can manage](/img/blog/openbot-openmausbot-memory-openbot-agent-access.png)

## OpenMausBot: shared memory for a team of Bots

[OpenMausBot](https://github.com/milind-soni/OpenMausBot) (also called MausBot) is an open-source Grok Bot alternative: a desktop app where every chat in the sidebar is a real agent, running `claude` or `codex` locally. Each Bot has its own instructions, scheduled routines, and the ability to hand work to another Bot. Like OpenBot's agents, each Bot keeps its own conversation and learned context. One Bot cannot see what another worked out, and a scheduled routine starts every run from zero.

The Hindsight integration gives each Bot its own memory bank plus one shared bank for the whole team, and lets Bots read the banks your other agents (Claude Code, ChatGPT, Hermes, OpenClaw) already write to.

| Bank | Holds | Written by |
|---|---|---|
| `openmausbot::<bot-name>` | What one Bot learns in its own work. A Bot named "Sales Researcher" uses `openmausbot::sales-researcher`. | That Bot |
| `openmausbot::shared` | What every Bot should know, handoffs between Bots, and the "About the user" profile. | Any Bot |
| Your other banks | Memory from your other AI tools. | Those tools only; Bots read them |

Connecting the server gives a Bot the memory *tools*; a skill pack gives it the *habit*. There are six skills, each with a description that tells the Bot when to use it: `memory-setup`, `memory-context` (recall before acting), `memory-retain` (save outcomes and decisions), `memory-reflect` (reason over history), `routine-memory` (carry state between scheduled runs), and `bot-handoff` (pass work between Bots through the shared bank). The skills never call a destructive tool like `delete_bank` or `clear_memories`; if something should be deleted, the Bot tells you and you do it from the Hindsight dashboard.

### Setup

Hindsight is not in OpenMausBot's hosted-apps catalog, which is limited to partner apps, so you add it yourself as a custom MCP server. It takes about a minute and uses the same browser sign-in.

1. In OpenMausBot, open **Settings → MCP** and add a server.
2. Point it at Hindsight. Multi-bank browser sign-in (recommended, no API key):

   ```json
   { "url": "https://api.hindsight.ai/mcp" }
   ```

   Or scope one connection to a single bank, or to a self-hosted server, with an API key:

   ```text
   URL:    https://api.hindsight.ai/mcp/<bank>/
   Header: Authorization: Bearer hsk_…
   ```

   A key comes from the [Connect page](https://ui.hindsight.ai/connect) of Hindsight Cloud.
3. Enable the server **per Bot** under **Bot access**. A Bot reaches the memory tools only once it is turned on for it.
4. **Name the Bot first.** Its name becomes its bank id, so a Bot still called "OpenMausBot" is asked for a name before setup continues.

You can also drive the whole thing from a prompt: paste [`connect-prompt.md`](https://github.com/hindsightai/hindsight/blob/main/hindsight-integrations/openmausbot/connect-prompt.md) to any Bot. It walks the sign-in and then carries the same rules the skills carry, which bank to write to, when to recall, how to hand work off, and which tools never to call.

![OpenMausBot's "Your MCP servers" section, with the "Add MCP server" button](/img/blog/openbot-openmausbot-memory-add-mcp-server.png)

![The Hindsight MCP server in OpenMausBot, switched on and signed in, showing "Connected: 50 tools"](/img/blog/openbot-openmausbot-memory-hindsight-connected.png)

![Hindsight listed with a checkmark under "Your connections" in OpenMausBot, with a Manage button](/img/blog/openbot-openmausbot-memory-your-connections.png)
<!-- screenshot suggestion: the Bot access toggle enabling Hindsight for one Bot -->

## The same account, two different setups

Both integrations reach the same Hindsight Cloud account, so memory you build in one tool is readable from another. That is the point of putting it in Hindsight rather than inside each app. But the two setups are shaped differently, and it helps to know which you are using:

- **OpenBot's Memory setting** is a built-in choice. It moves one agent's memory into a per-agent bank with no configuration, and turns the built-in memory features off for that agent. It does not, on its own, share a bank between agents.
- **OpenMausBot's integration** is a custom MCP server plus a skill pack. The banks are explicit (`openmausbot::<bot>` and `openmausbot::shared`), and the sharing between Bots, and the reading of other tools' banks, is behavior the skills guide rather than a server-side rule.

Which brings up the honest part both integrations share. A skill or a prompt makes memory *available* and guides its use. It does not guarantee every relevant recall happens, because the model still chooses.

An OAuth connection also reaches every bank in the organization you authorize. The read-only discipline in the OpenMausBot skills is a convention in the skills, not a permission enforced by the server. If that is more access than you want to extend, authorize an organization that holds only the banks you are happy for agents to see.

## Learn more

- [OpenBot integration guide](/blog/2026/10/29/openbot-persistent-memory) and [the Apps-marketplace App](/blog/2026/11/12/hindsight-openbot-app): the connection that gives a shared bank, `reflect`, and self-hosting.
- [Grok Bot Can Read What Your Other AI Tools Already Learned](/blog/2026/10/09/grok-bot-agent-memory): the skill-pack approach OpenMausBot is modeled on.
- [OpenMausBot integration docs](/sdks/integrations/openmausbot) and the [skill pack on GitHub](https://github.com/hindsightai/hindsight/tree/main/hindsight-integrations/openmausbot).
- [OpenBot integration docs](/sdks/integrations/openbot) and the [MCP server reference](/developer/mcp-server) for the full tool list and bank-selection rules.
- [Hindsight](https://hindsight.ai/oss) is open source, with a hosted Hindsight Cloud. [Sign up free](https://ui.hindsight.ai/signup).
