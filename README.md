# Personal Agent for Slack

A sample Slack agent built with [Bolt for Python](https://docs.slack.dev/tools/bolt-python/) that answers as your agent and keeps your runbooks current. Runbooks are Slack canvases titled `Runbook: <topic>`. The agent answers from them, and it learns from the messages in your channels, so the runbooks it writes are the ones it answers from next time.

## Choose Your Framework

This repo contains the same app built with four different AI agent frameworks. Pick the one that fits your stack:

| App | Directory | Get Started | Framework |
|-----|-----------|-------------|-----------|
| **Claude Agent SDK** | `claude-agent-sdk/` | [View README](./claude-agent-sdk/README.md) | [claude-agent-sdk](https://platform.claude.com/docs/en/agent-sdk/overview) |
| **OpenAI Agents SDK** | `openai-agents-sdk/` | [View README](./openai-agents-sdk/README.md) | [openai-agents](https://openai.github.io/openai-agents-python/) |
| **Pydantic AI** | `pydantic-ai/` | [View README](./pydantic-ai/README.md) | [pydantic-ai](https://ai.pydantic.dev/) |
| **Vercel AI SDK** | `vercel-ai-sdk/` | [View README](./vercel-ai-sdk/README.md) | [ai](https://ai-python.dev/) |

All implementations share the same Slack listener layer and the same user experience. The only difference is how the agent is defined and executed under the hood. The `vercel-ai-sdk/` template also deploys to Vercel Functions and keeps installations, conversation history, and `SOUL.md` in Vercel storage.

## Claude Code, Codex, Cursor, and Other Coding Agents

Install the [Slack MCP and Skills Plugin](https://docs.slack.dev/ai/slack-skills-plugin/) so your coding agent can create, run, and deploy Slack apps, look up Web API methods and scopes, and build Block Kit without guessing.

`.github/workflows/agent-skills.yml` checks daily for a new [release](https://github.com/slackapi/slack-skills-plugin/releases) of the agent skills in each `skills-lock.json` and opens a pull request when they change. To let it open pull requests in your own repository, turn on **Allow GitHub Actions to create and approve pull requests** in **Settings > Actions > General**.

### Claude Code

Run this in a Claude Code session:

```
/plugin marketplace add slackapi/slack-skills-plugin
/plugin install slack@slack
```

**Enable auto-updates**: `/plugin` > Marketplaces > `slack` > Enable auto-update.

### Codex

Run this in your terminal:

```sh
codex plugin marketplace add slackapi/slack-skills-plugin
codex plugin add slack@slack
```

### Cursor

Run this in a Cursor Agent chat:

```
/add-plugin slack
```

### Other agents

Install the skills with `npx skills`, using your [agent's identifier](https://github.com/vercel-labs/skills#supported-agents):

```sh
npx skills add slackapi/slack-skills-plugin -y -a <agent>

# For example, OpenCode
npx skills add slackapi/slack-skills-plugin -y -a opencode
```

## What It Can Do

The personal agent interacts with you through five entry points:

* **App Home** — Displays a welcome message with instructions on how to interact.
* **Direct Messages** — Message the agent directly to find a runbook or triage a request. It responds in-thread, maintaining context across follow-ups.
* **Channel @mentions** — Mention the agent in a channel with a request. It answers from a runbook when one covers it, or offers to start one.
* **Channel messages** — The agent follows along in channels it's a member of. When a message settles something worth keeping, the agent adds it to your runbooks on its own.
* **Assistant Panel** — Click _Add Agent_ in Slack, select the agent, and pick from suggested prompts or type a message.

The agent's voice and answers are shaped by a `SOUL.md` file that the owner (set via `OWNER_USER_ID`) creates through an interview or edits directly. The owner also has access to the `/brief` command, which searches recent mentions and requests and lists what needs attention.

With the bot token, the agent lists, reads, and creates runbooks. When you connect the [Slack MCP Server](https://github.com/slackapi/slack-mcp-server) from the Home tab, the agent works with runbooks as you instead, which can also update existing runbooks. When the agent changes a runbook, it tells you with an ephemeral message only you can see.

## Using the App

Once the agent is running, there are several ways to interact:

* **App Home** — Open the agent in Slack and click the _Home_ tab to see a welcome message, the Slack MCP Server status, and, for the owner, whether `SOUL.md` is set up.
* **Direct Messages** — Open a DM with the agent. Pick a suggested prompt or type your own message, and the agent replies to every message in a thread. The owner and guests see different suggested prompts.
* **Channel @mentions** — Invite the agent to a channel by typing `/invite @agent-name`, then @mention it with your message. It responds in a thread so the channel stays clean. Anyone can @mention it to start their own conversation.
* **Threads the agent is in** — Once the agent has replied in a channel thread, it replies to anyone's follow-ups in that thread without an @mention, for 24 hours after the last reply. Each person keeps their own conversation context.
* **Channel messages** — The agent reads other messages in channels it's a member of and learns from them without replying. When a message settles something worth keeping, the agent adds it to a runbook and sends the author an ephemeral note with the link.
* **Assistant Panel** — Click _Add Agent_ in the top-right corner of Slack, select the agent, and pick a suggested prompt or type a message.
* **Stop button** — While the agent is thinking, click the stop button on its loading indicator. The agent stops the run, posts _Stopped._ in the thread, and sends no reply.
* **`/brief`** — Only the owner can run `/brief`, and it needs the Slack MCP Server connected from the Home tab. The agent searches recent mentions and requests and replies with an ephemeral brief only the owner can see. Anyone else gets a note that the command is for the owner.

For full setup instructions, pick a framework above and follow the README in that directory.
