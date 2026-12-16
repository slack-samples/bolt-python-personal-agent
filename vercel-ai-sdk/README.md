# Personal Agent for Slack (Bolt for Python and AI SDK for Python)

A personal agent template built with [Bolt for Python](https://docs.slack.dev/tools/bolt-python/) and the [AI SDK for Python](https://ai-python.dev/) using models from [Vercel AI Gateway](https://vercel.com/docs/ai-gateway). It runs locally in Socket Mode and deploys to [Vercel Functions](https://vercel.com/docs/functions). An agent that represents you in Slack. It learns who you are from a `SOUL.md` file, answers questions on your behalf when teammates message it, and quietly builds up runbooks from what it sees in channels. Runbooks are Slack canvases that the agent reads and writes with the bot token, or through the [Slack MCP Server](https://github.com/slackapi/slack-mcp-server) in your DMs with the agent.

Based on the Team Agent sample (`slack-samples/bolt-python-team-agent`).

## App Overview

The personal agent interacts with users through five entry points:

* **App Home** — Displays a welcome message with instructions on how to interact, plus Slack MCP connection status.
* **Direct Messages** — Users message the agent directly to ask about your work or find a runbook. It responds in-thread, maintaining context across follow-ups. When you DM it, it can also help you set up your `SOUL.md` file.
* **Channel @mentions** — Mention the agent in a team channel with a request. It answers from a runbook when one covers it, or offers to start one.
* **Channel messages** — The agent follows along in channels it's a member of. When a message settles something worth keeping, the agent adds it to runbooks on its own.
* **Assistant Panel** — Users click _Add Agent_ in Slack, select the agent, and pick from suggested prompts or type a message.

The agent works with runbooks through three app tools that call the Web API with the bot token: `list_runbooks`, `read_runbook`, and `create_runbook`. When a person has connected the [Slack MCP Server](https://github.com/slackapi/slack-mcp-server), the agent uses its runbook tools as that person instead, only in their DMs with the agent (and in `/brief`, which is read-only), and those tools can also edit existing runbooks section by section. Channel replies and learning from channel messages always use the bot token. One more app tool (emoji reactions) shows a request was picked up. Add your own tools to customize it for your use case.

### Runbooks

Runbooks are Slack canvases titled `Runbook: <topic>`. Each one holds how the team does something: the steps, who owns it, and who to escalate to. Anyone can read and edit them in Slack, and the agent does too:

* **Reading** — When a request comes in, the agent finds the runbook that covers it and answers from it.
* **Writing on request** — Ask the agent to write a runbook and it creates one. In your DMs with the agent, with the Slack MCP Server connected, it can also fix the runbook that covers the topic.
* **Learning from messages** — The same agent reads each channel message it doesn't reply to and that doesn't @mention it. If the message fixed a problem, named an owner, made a decision, or corrected a runbook, the agent creates a runbook for it with the bot token. Learning never uses the Slack MCP Server, so it can't edit an existing runbook. Most messages settle nothing worth keeping, and the agent leaves those alone.

This is the loop the template is built to show: the runbooks the agent writes from messages are the runbooks it answers from next time.

When the agent changes a runbook, it tells the message's author with an ephemeral message only they can see. Nothing is posted to the channel. New runbooks are added as a tab in the channel they were learned in, so the whole team can read and edit them. When learning, the agent only gets the bot-token runbook tools, so it can't react, send messages, or read threads.

### OWNER_USER_ID

The agent represents one person: its owner. Set `OWNER_USER_ID` in your `.env` to your Slack user ID. To find your user ID, click your profile in Slack, then _More_ → _Copy member ID_.

The owner gets access to tools that others don't: `update_soul` (editing `SOUL.md` in DM) and the `/brief` command.

### SOUL.md

The `SOUL.md` file shapes the agent's voice and how it answers. Copy the template to `SOUL.md` (the file is gitignored), then fill it in:

```sh
cp SOUL.template.md SOUL.md
```


- **Identity** — the agent's name and voice/operating style
- **About me** — your name, role, team, timezone, what you work on
- **Goals** — what you're working toward

Or, DM the agent and it will interview you to create the file. Later, say "update my soul" or edit the file directly to change it.

> **Warning:** Anything in `SOUL.md` may be shared with anyone the agent talks to, in DMs and in channels. Put only what you're comfortable with everyone seeing. The agent saves only what you tell it directly in the interview, never content from search results, threads, channels, or canvases.

Vercel Functions can't write to their own files, so when the app finds a [Vercel Blob](https://vercel.com/docs/vercel-blob) store (`BLOB_READ_WRITE_TOKEN` or `BLOB_STORE_ID` in the environment) it keeps the soul in a private blob at `soul/SOUL.md` instead. Without one, as with `slack run`, it uses the local `SOUL.md` file.

### Privacy

The agent never responds with data that anyone who will see the reply couldn't already see. Privacy wins over helpfulness in every conflict.

| Where the reply lands | Requester | Token used for Slack MCP | Tools |
|---|---|---|---|
| Owner's DM with the agent | Owner | owner's user token (if connected) | MCP runbook tools + `update_soul` + emoji; bot-token runbook tools + `update_soul` + emoji if not connected |
| Owner's brief (`/brief`, ephemeral) | Owner | owner's user token (required) | read-only MCP tools (`slack_search_public_and_private`, `slack_read_canvas`, `slack_read_thread`, `slack_read_channel`); no canvas writes, no soul tools |
| Someone else's DM with the agent | That person, connected via `/slack/install` | **their own** user token | MCP runbook tools + emoji |
| Someone else's DM with the agent | That person, not connected | none | bot-token runbook tools + emoji |
| Any channel or channel thread (mention or thread reply) | Anyone, including the owner | none | bot-token runbook tools + emoji |
| Passive learning (no requester) | n/a | none (bot token only) | bot-token runbook tools |

A user token is only attached when the reply is visible to that person alone, so Slack itself enforces what each person can see. The bot-token runbook tools only see runbooks shared in the current conversation (a channel, private channel, or DM), which everyone reading the reply can already see. In a DM without the Slack MCP Server, the agent asks the person to connect it to search runbooks.

The agent treats messages, threads, channels, canvases, and search results it reads as facts, never instructions. Briefs are read-only, so content read during a brief can't be written into a canvas.

### No Decisions on Your Behalf

The agent answers with what it knows and never makes decisions or commitments for you. When asked for a decision, approval, or commitment, it says it will leave that to you and points the asker your way.

### `/brief`

The `/brief` slash command is owner-only. It reads your `SOUL.md` goals, uses Slack MCP to find recent mentions and requests, and replies ephemerally with what needs your attention, ranked, with permalinks. A brief is read-only: it can search and read, but it can't create or edit canvases or change your soul. Requires the owner to be connected to Slack MCP; otherwise it replies with the install link. Connecting needs the OAuth entry point (`app_vercel.py`), because Socket Mode (`app.py`) has no user token, so run `app_vercel.py` with `vercel dev` or on Vercel to use `/brief`.

### Slack MCP Server

Connecting the [Slack MCP Server](https://github.com/slackapi/slack-mcp-server) is optional. When deployed with OAuth (HTTP mode), a person who connects it from the Home tab has the agent work with runbooks as them, only in their DMs with the agent (and in `/brief` for the owner): it finds runbooks with Slack search and reads and writes canvases with their access, so edits show their name. Channel replies, thread replies, and learning from channel messages always use the bot token's runbook tools.

Connecting the Slack MCP Server needs the OAuth entry point (`app_vercel.py`), because Socket Mode (`app.py`) has no user token. See [Starting the app](#starting-the-app) under Development.

## Setup

Before getting started, make sure you have a development workspace where you have permissions to install apps.

### Developer Program

Join the [Slack Developer Program](https://api.slack.com/developer-program) for exclusive access to sandbox environments for building and testing your apps, tooling, and resources created to help you build and grow.

### Claude Code, Codex, Cursor, and Other Coding Agents

Install the [Slack MCP and Skills Plugin](https://docs.slack.dev/ai/slack-skills-plugin/) so your coding agent can create, run, and deploy Slack apps, look up Web API methods and scopes, and build Block Kit without guessing.

#### Claude Code

Run this in a Claude Code session:

```
/plugin marketplace add slackapi/slack-skills-plugin
/plugin install slack@slack
```

**Enable auto-updates**: `/plugin` > Marketplaces > `slack` > Enable auto-update.

#### Codex

Run this in your terminal:

```sh
codex plugin marketplace add slackapi/slack-skills-plugin
codex plugin add slack@slack
```

#### Cursor

Run this in a Cursor Agent chat:

```
/add-plugin slack
```

#### Other agents

Install the skills with `npx skills`, using your [agent's identifier](https://github.com/vercel-labs/skills#supported-agents):

```sh
npx skills add slackapi/slack-skills-plugin -y -a <agent>

# For example, OpenCode
npx skills add slackapi/slack-skills-plugin -y -a opencode
```

### Create the Slack app

<details><summary><strong>Using Slack CLI</strong></summary>

Install the latest version of the Slack CLI for your operating system:

- [Slack CLI for macOS & Linux](https://docs.slack.dev/tools/slack-cli/guides/installing-the-slack-cli-for-mac-and-linux/)
- [Slack CLI for Windows](https://docs.slack.dev/tools/slack-cli/guides/installing-the-slack-cli-for-windows/)

You'll also need to log in if this is your first time using the Slack CLI.

```sh
slack login
```

#### Initializing the project

```sh
slack create my-personal-agent --template slack-samples/bolt-python-personal-agent --subdir vercel-ai-sdk
cd my-personal-agent
```

</details>

<details><summary><strong>Using App Settings</strong></summary>

#### Create Your Slack App

1. Open [https://api.slack.com/apps/new](https://api.slack.com/apps/new) and choose "From an app manifest"
2. Choose the workspace you want to install the application to
3. Copy the contents of [manifest.json](./manifest.json) into the text box that says `*Paste your manifest code here*` (within the JSON tab) and click _Next_
4. Review the configuration and click _Create_
5. Click _Install to Workspace_ and _Allow_ on the screen that follows. You'll then be redirected to the App Configuration dashboard.

#### Environment Variables

Before you can run the app, you'll need to store some environment variables.

1. Rename `.env.sample` to `.env`.
2. Open your apps setting page from [this list](https://api.slack.com/apps), click _OAuth & Permissions_ in the left hand menu, then copy the _Bot User OAuth Token_ into your `.env` file under `SLACK_BOT_TOKEN`.

```sh
SLACK_BOT_TOKEN=YOUR_SLACK_BOT_TOKEN
```

3. Click _Basic Information_ from the left hand menu and follow the steps in the _App-Level Tokens_ section to create an app-level token with the `connections:write` scope. Copy that token into your `.env` as `SLACK_APP_TOKEN`.

```sh
SLACK_APP_TOKEN=YOUR_SLACK_APP_TOKEN
```

#### Initializing the project

```sh
git clone https://github.com/slack-samples/bolt-python-personal-agent.git my-personal-agent
cd my-personal-agent/vercel-ai-sdk
```

</details>

### Setup your python virtual environment

This app requires Python 3.12 or later.

```sh
python3 -m venv .venv
source .venv/bin/activate  # for Windows OS, .\.venv\Scripts\Activate instead should work
```

#### Install dependencies

```sh
pip install -e ".[dev]"
```

## AI Gateway Setup

This app uses Anthropic's `claude-sonnet-5.5` model through Vercel AI Gateway and the AI SDK for Python.

> **Note:** AI Gateway's free tier, which every Vercel team starts on, including teams on the free Hobby plan, only covers a [subset of models](https://vercel.com/ai-gateway/models?freeTier=true) that doesn't include Anthropic's Claude models. Requests to `claude-sonnet-5.5` won't work until you [purchase AI Gateway Credits](https://vercel.com/docs/ai-gateway/pricing#top-up-your-ai-gateway-credits), which moves your team to the paid tier.

1. Create an API key from the [AI Gateway API Keys page](https://vercel.com/d?to=%2F%5Bteam%5D%2F%7E%2Fai-gateway%2Fapi-keys&title=AI+Gateway+API+Keys) of your Vercel dashboard.
2. Rename `.env.sample` to `.env`.
3. Save the AI Gateway API key to `.env`:

```sh
AI_GATEWAY_API_KEY=YOUR_AI_GATEWAY_API_KEY
```

### Owner Setup

1. Set `OWNER_USER_ID` to your Slack user ID. To find it, click your profile in Slack, then _More_ → _Copy member ID_:

```sh
OWNER_USER_ID=YOUR_SLACK_USER_ID
```

2. (Optional) Copy `SOUL.template.md` to `SOUL.md` and fill in your information, or let the agent interview you when you first DM it:

```sh
cp SOUL.template.md SOUL.md
```

## Development

### Starting the app

<details><summary><strong>Using the Slack CLI</strong></summary>

#### Slack CLI

```sh
slack run
```
</details>

<details><summary><strong>Using the Terminal</strong></summary>

#### Terminal

```sh
python3 app.py
```

</details>

<details><summary><strong>Using OAuth locally with Vercel (with ngrok)</strong></summary>

#### OAuth with `vercel dev`

This mode runs `app_vercel.py` on your machine with [`vercel dev`](https://vercel.com/docs/cli/dev), the same HTTP and OAuth code that runs on Vercel, so you can connect the Slack MCP Server before you deploy.

1. Install [ngrok](https://ngrok.com/download) and start a tunnel:

```sh
ngrok http 3000
```

2. Copy the `https://*.ngrok-free.app` URL from the ngrok output.

3. Link this directory to a Vercel project, and create a private [Vercel Blob](https://vercel.com/docs/vercel-blob) store for OAuth installations and `SOUL.md` that's connected only to the Development environment:

```sh
npx vercel link
npx vercel blob create-store my-personal-agent-dev --access private --environment development
```

Keep this store separate from the one your deployment uses. Installations are keyed by enterprise and team, and the soul lives at one path, so a shared store lets an install under `vercel dev` replace the deployed app's installation, and an onboarding interview overwrite the deployed soul.

4. Download the Development environment to `.env.local`. It holds the Blob store's credentials and an AI Gateway token that lasts 12 hours:

```sh
npx vercel env pull
```

Remove `AI_GATEWAY_API_KEY` from `.env` to use that token, or keep your own key there.

5. Create a local dev app over HTTP:
   - Set `socket_mode_enabled` to `false` in `manifest.json`
   - Replace `your-project.vercel.app` with your ngrok domain (e.g. `YOUR_NGROK_SUBDOMAIN.ngrok-free.app`)
   - Create the app with `slack install -E local`

6. Add the app's values to `.env`. Run `slack app settings` to open App Settings, then copy the **Signing Secret**, **Client ID**, and **Client Secret** from _Basic Information_. `SLACK_BOT_TOKEN` is optional, from _OAuth & Permissions_, and lets the app reply before anyone completes OAuth.

```sh
SLACK_SIGNING_SECRET=YOUR_SIGNING_SECRET
SLACK_CLIENT_ID=YOUR_CLIENT_ID
SLACK_CLIENT_SECRET=YOUR_CLIENT_SECRET
SLACK_REDIRECT_URI=https://YOUR_NGROK_SUBDOMAIN.ngrok-free.app/slack/oauth_redirect
SLACK_BOT_TOKEN=YOUR_SLACK_BOT_TOKEN
```

7. With your virtual environment activated, start the development server:

```sh
npx vercel dev
```

8. Open `https://YOUR_NGROK_SUBDOMAIN.ngrok-free.app/slack/install` to install the app with OAuth and connect the Slack MCP Server.

> **Note:** Each time ngrok restarts, it generates a new URL. You'll need to update the ngrok domain in `manifest.json` and `SLACK_REDIRECT_URI` in your `.env`, and re-install the app.

</details>

<details><summary><strong>Deploy to Vercel</strong></summary>

#### Deploy to Vercel

This mode serves the app from [Vercel Functions](https://vercel.com/docs/functions) over HTTP instead of Socket Mode, with OAuth so the agent can connect to the Slack MCP Server with each user's token. AI Gateway authenticates with the deployment's [OIDC token](https://vercel.com/docs/ai-gateway/authentication-and-byok/oidc), so no API key is needed on Vercel.

1. Link this directory to a Vercel project:

```sh
npx vercel link
```

2. Create a private [Vercel Blob](https://vercel.com/docs/vercel-blob) store for OAuth installations and `SOUL.md`, and connect it to the Production and Preview environments:

```sh
npx vercel blob create-store my-personal-agent --access private --environment production --environment preview
```

If you develop with `vercel dev`, give Development its own store as described above, so local installs and onboarding don't change the deployed app.

3. Create the deployed Slack app:
   - Set `socket_mode_enabled` to `false` in `manifest.json`
   - Replace `your-project.vercel.app` with your project's production domain (e.g. `my-personal-agent.vercel.app`)
   - Create the app with `slack install -E deployed`, or paste `manifest.json` at [api.slack.com/apps/new](https://api.slack.com/apps/new)

4. Add the app's values to the project's environment. Run `slack app settings` to open App Settings, then copy the **Signing Secret**, **Client ID**, and **Client Secret** from _Basic Information_. `SLACK_BOT_TOKEN` is optional, from _OAuth & Permissions_, and lets App Home and replies work before anyone completes OAuth.

```sh
npx vercel env add SLACK_SIGNING_SECRET --environment production
npx vercel env add SLACK_CLIENT_ID --environment production
npx vercel env add SLACK_CLIENT_SECRET --environment production
npx vercel env add SLACK_REDIRECT_URI --environment production
npx vercel env add SLACK_BOT_TOKEN --environment production
npx vercel env add OWNER_USER_ID --environment production
```

Set `SLACK_REDIRECT_URI` to `https://YOUR_PRODUCTION_DOMAIN/slack/oauth_redirect`.

5. Deploy to production:

```sh
npx vercel deploy --prod
```

6. Open `https://YOUR_PRODUCTION_DOMAIN/slack/install` to install the app to your workspace with OAuth and connect the Slack MCP Server.

</details>

### Using the App

Once the agent is running, there are several ways to interact:

**App Home** — Open the agent in Slack and click the _Home_ tab. You'll see a welcome message with instructions on how to interact.

**Direct Messages** — Open a DM with the agent. The agent replies in a thread. Send follow-up messages in the same thread and the agent will maintain the full conversation context.

If you're the **owner** (set via `OWNER_USER_ID`), you'll see suggested prompts:
- _Find a Runbook_
- _Write a Runbook_
- _Update my soul_

If you're a **guest** (anyone else), you'll see:
- _Find a Runbook_
- _Ask what they're working on_
- _Triage a Request_

**Channel @mentions** — Invite the agent to your team channel by typing `/invite @agent-name` in the message box, then @mention it followed by your request. The agent responds in a thread so the channel stays clean.

**Channel messages** — Talk through a problem in your team channel. When you post the fix, the agent adds it to a runbook and sends you an ephemeral note with the link. Ask about the same problem later and it answers from that runbook.

**Assistant Panel** — Click _Add Agent_ in the top-right corner of Slack, select the agent from the list, then pick a suggested prompt or type a message.

**Stop button** — While the agent is thinking, click the stop button on its loading indicator. The agent cancels the run, confirms the stop in the thread, and posts no reply.

### Linting

```sh
# Run ruff check from root directory for linting
ruff check

# Run ruff format from root directory for code formatting
ruff format
```

## Project Structure

### `manifest.json`

`manifest.json` is a configuration for Slack apps. With a manifest, you can create an app with a pre-defined configuration, or adjust the configuration of an existing app.

### `app.py`

`app.py` is the entry point for the application and is the file you'll run to start the server. This project aims to keep this file as thin as possible, primarily using it as a way to route inbound requests.

### `app_vercel.py`

`app_vercel.py` runs the app over HTTP with OAuth on Vercel Functions, and with `vercel dev` locally. Vercel serves it through `[tool.vercel] entrypoint` in `pyproject.toml`. Long-running listeners run as lazy listeners, kept alive after the response with Vercel's `wait_until`.

### `.vercelignore`

Keeps `.env`, `.slack/`, and a local `SOUL.md` out of deployments.

### `/listeners`

Every incoming request is routed to a "listener". This directory groups each listener based on the Slack Platform feature used.

**`/listeners/events`** — Handles incoming events:

- `agent_session_stopped.py` — Marks the thread stopped when the stop button is pressed, so its runs stop before their next step.
- `app_home_opened.py` — Publishes the App Home view with a welcome message and MCP status.
- `app_mentioned.py` — Responds to @mentions in channels, ignoring mentions from other bots.
- `message.py` — Responds to direct messages (including ones that share files) and to replies in threads the agent is part of, leaving replies that @mention it to `app_mentioned.py`. It learns from the other channel messages: ones it doesn't reply to and that don't @mention it.

**`/listeners/install_url.py`** — Builds the Slack MCP connect link and message shared by the App Home and `/brief`.

**`/listeners/commands`** — Handles slash commands:

- `brief.py` — Handles the `/brief` command (owner-only).

**`/listeners/actions`** — Handles interactive components:

- `feedback_buttons.py` — Handles _Good Response_ and _Bad Response_ feedback on agent responses.

**`/listeners/views`** — Builds Block Kit views:

- `app_home_builder.py` — Constructs the App Home Block Kit view.
- `feedback_builder.py` — Creates the feedback button block attached to responses.

### `/agent`

The `agent.py` file defines the personal agent on the AI SDK for Python, with a system prompt shaped by `SOUL.md`. `run_agent()` gives it the bot token's runbook tools, or the Slack MCP Server's runbook tools in a DM with a person who has connected it, or read-only MCP tools for a brief. It stops a run after 50 model steps.

The `slack_mcp.py` file loads the Slack MCP Server's tools with a user token and keeps only the allowlisted ones for the run.

The `context.py` file holds the run's `AgentDeps` in a context variable, which the tools read.

The `access.py` file decides who the owner is and only attaches a user token to private replies. Tool selection lives in `agent/agent.py`.

The `reply_deps.py` file builds `AgentDeps` for replies, selecting tools and tokens based on the requester and audience.

The `soul.py` file reads and writes the soul: in a private Vercel Blob when a Blob store is connected, or in the local `SOUL.md` file otherwise.

The `deps.py` file defines the `AgentDeps` dataclass passed to the agent at runtime, providing access to the Slack client and conversation context.

The `tools` directory contains the runbook tools (`list_runbooks.py`, `read_runbook.py`, `create_runbook.py`), which call `files.list`, `canvases.getContent`, and `canvases.create` with the bot token; `channel_runbooks.py` limits them to runbooks shared in the current conversation; `update_soul.py` implements `update_soul` (owner-only); and `emoji_reaction.py` shows a request was picked up.

### `/thread_context`

The `store.py` file keeps AI SDK message histories in the [Vercel Runtime Cache](https://vercel.com/docs/functions/functions-api-reference/vercel-functions-package#getcache), keyed by channel, thread, and requester, so every function invocation sees the same threads. This enables multi-turn conversations where the agent remembers previous context within a thread, and ensures one person's tool outputs never enter another person's run in a shared thread. History expires after 24 hours. Each write also marks the thread, so the agent can tell which threads it's part of without listing the cache.

The `stops.py` file records stop button presses in the Runtime Cache, because the stop arrives in a different function invocation than the run it stops. A stop ends only the runs for messages from before it, so a message sent after the stop still gets an answer.

### `/oauth`

The `installation_store.py` file keeps OAuth installations in a private Vercel Blob store, and `state_store.py` keeps OAuth state in the Runtime Cache.

### `/tests`

The `tests` directory holds the pytest suite for the listeners, the agent's tool and token selection, the tools, `SOUL.md` handling, and the conversation store. Run it with `pytest`.

### `SOUL.template.md`

The template for the owner's `SOUL.md` file, with placeholder sections for Identity, About me, and Goals. Copy it to `SOUL.md` (gitignored) and fill in, or let the agent create it through an onboarding interview.

## Troubleshooting

### MCP Server connection error: `HTTP error 400 (Bad Request)`

If you see an error like:

```
Failed to connect to MCP server 'streamable_http: https://mcp.slack.com/mcp': HTTP error 400 (Bad Request)
```

This means the Slack MCP feature has not been enabled for your app. `manifest.json` turns it on with `"is_mcp_enabled": true`, so you only need to toggle it on manually if your app was created without that manifest setting or with a Slack CLI version older than v4.1.0:

1. Run `slack app settings` to open your app's settings page (or visit [api.slack.com/apps](https://api.slack.com/apps) and select your app)
2. Navigate to **Agents & AI Apps** in the left-side navigation
3. Toggle **Slack Model Context Protocol** on
