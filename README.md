# langgraph-slack-qa-bot

A LangGraph agent that answers employee questions over a synthetic B2B startup
knowledge base (**Northstar Signal**), delivered through a Slack bot. Every
answer is grounded in a read-only SQLite database of customer calls, support
tickets, internal docs and comms, competitor research, and structured
customer/implementation data.

See [DESIGN.md](DESIGN.md) for the design rationale and
[qa_agent/](qa_agent/) for the implementation.

## Prerequisites

- Python ≥ 3.13
- [uv](https://docs.astral.sh/uv/)
- An OpenAI API key with access to the configured model(s)
- A Slack workspace where you can install a custom app

## Install

```sh
uv sync                 # create the venv and install dependencies
cp .env.example .env    # then fill in the values below
```

The database ships in the repo at `database/synthetic_startup.sqlite` — no
seeding step.

## Environment

Fill in [.env](.env) (git-ignored). Only the first three are required:

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `OPENAI_API_KEY` | yes | — | OpenAI key for the agent and eval judge |
| `SLACK_BOT_TOKEN` | for Slack | — | Bot token (`xoxb-…`) |
| `SLACK_APP_TOKEN` | for Slack | — | App-level token (`xapp-…`, Socket Mode) |
| `MODEL` | no | `gpt-5.4` | Agent model |
| `JUDGE_MODEL` | no | `gpt-5.4-mini` | Eval judge model |
| `REASONING_EFFORT` | no | `medium` | Agent reasoning effort |
| `DB_PATH` | no | `database/synthetic_startup.sqlite` | SQLite database path |
| `MAX_SQL_ROWS` | no | `50` | Row cap for the `run_sql` tool |
| `SEARCH_K` | no | `6` | Default `search_artifacts` hit count |
| `SLACK_MAX_WORKERS` | no | `4` | Concurrent Slack conversations |
| `EVAL_CONCURRENCY` | no | `3` | Concurrent eval cases |

The CLI and evals only need `OPENAI_API_KEY`. The Slack tokens are only needed
to run the bot.

## Slack app setup

The bot uses **Socket Mode** (an outbound WebSocket), so there's no public URL
to host or verify.

1. Create an app at [api.slack.com/apps](https://api.slack.com/apps) → **From
   scratch**, pick your workspace.
2. **Socket Mode** → toggle **Enable Socket Mode** on.
3. **Basic Information → App-Level Tokens** → generate a token with the
   `connections:write` scope. This is `SLACK_APP_TOKEN` (`xapp-…`).
4. **OAuth & Permissions → Bot Token Scopes**, add:
   `app_mentions:read`, `chat:write`, `im:read`, `im:history`.
5. **Event Subscriptions → Subscribe to bot events**, add:
   `app_mention` and `message.im`.
6. **App Home** → enable the **Messages Tab** and allow users to DM the app.
7. **Install App** to the workspace, then copy the **Bot User OAuth Token**
   (`xoxb-…`) into `SLACK_BOT_TOKEN`.
8. Invite the bot to a channel (`/invite @your-bot`) or DM it directly.

## Run

```sh
uv run qa "which customer's issue started after the taxonomy rollout?"
uv run qa                # interactive multi-turn CLI session
uv run qa-slack          # run the Slack bot (Socket Mode); or: uv run main.py
uv run qa-eval           # run the golden-dataset evals
```

Once `qa-slack` is running, @-mention the bot in a channel or DM it. Each Slack
thread is a separate conversation with its own memory.
