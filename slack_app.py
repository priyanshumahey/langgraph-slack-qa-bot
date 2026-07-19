"""Slack Bolt adapter (Socket Mode) for the LangGraph QA bot.

This module owns everything Slack-specific: connecting over Socket Mode,
receiving messages, and posting replies. The actual question-answering is
delegated to `answer_question`, which is currently a placeholder and will be
swapped for the LangGraph agent once it exists.

"""

from __future__ import annotations

import logging
import os
import re

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = App(token=os.environ["SLACK_BOT_TOKEN"])

# Matches Slack user/bot mentions like "<@U123ABC>" so we can strip the bot's
# own @-mention out of the incoming text before handing it to the agent.
_MENTION_RE = re.compile(r"<@[^>]+>")


def _clean_text(text: str | None) -> str:
    """Remove @-mentions and surrounding whitespace from an incoming message."""
    return _MENTION_RE.sub("", text or "").strip()


def answer_question(question: str, thread_id: str) -> str:
    """Return an answer for `question` within the conversation `thread_id`.

    Placeholder until the LangGraph agent is wired in. `thread_id` will become
    the LangGraph checkpointer thread id so multi-turn memory is per-thread.
    """
    logger.info("answer_question called (thread_id=%s): %r", thread_id, question)
    return (
        f"👋 I'm connected to Slack, but my brain (the LangGraph agent) isn't "
        f"wired up yet.\n\n> You asked: {question or '(nothing)'}"
    )


def _respond(event: dict, say, client) -> None:
    """Shared handling: post a placeholder, answer, then update it in place."""
    channel = event["channel"]
    # Reply in a thread so channels stay tidy and each conversation is isolated.
    thread_ts = event.get("thread_ts") or event["ts"]
    question = _clean_text(event.get("text"))

    if not question:
        say(text="Ask me a question and I'll dig through the knowledge base. 🔎",
            thread_ts=thread_ts)
        return

    # Post an immediate "thinking" placeholder so the user isn't left hanging,
    # then edit that same message once the answer is ready.
    placeholder = say(text="_Thinking…_ :hourglass_flowing_sand:", thread_ts=thread_ts)

    try:
        answer = answer_question(question, thread_id=thread_ts)
    except Exception:  # noqa: BLE001 - surface a friendly error, keep the bot alive
        logger.exception("Failed to answer question")
        answer = "⚠️ Something went wrong while answering. Please try again."

    client.chat_update(channel=channel, ts=placeholder["ts"], text=answer)


@app.event("app_mention")
def handle_app_mention(event, say, client):
    """Someone @-mentioned the bot in a channel."""
    _respond(event, say, client)


@app.event("message")
def handle_message(event, say, client):
    """Direct messages to the bot (channel_type == "im").

    We ignore bot messages, edits/deletes, and any message subtype so we only
    react to genuine user DMs. Channel mentions are handled by app_mention.
    """
    if event.get("bot_id") or event.get("subtype"):
        return
    if event.get("channel_type") != "im":
        return
    _respond(event, say, client)


def main() -> None:
    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    logger.info("⚡️ Slack QA bot is starting (Socket Mode)…")
    handler.start()


if __name__ == "__main__":
    main()
