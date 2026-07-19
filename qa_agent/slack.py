"""Slack Bolt (Socket Mode) interface layer for the Q&A agent.

Owns everything Slack-specific: connecting over Socket Mode, receiving mentions
and DMs, and posting replies. Question answering is delegated to the LangGraph
agent. Each Slack thread maps to one agent conversation (``thread_ts`` becomes
the checkpointer ``thread_id``), so replies stay threaded and multi-turn memory
is per-conversation.

Socket Mode keeps an outbound WebSocket to Slack, so there is no public endpoint
to secure: inbound requests are authenticated by Slack over that connection using
the app- and bot-level tokens, and tool access stays server-side.
"""
from __future__ import annotations

import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from .agent import ToolCall, build_agent, stream_turn
from .config import settings

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Matches Slack mentions like "<@U123ABC>" so we can strip the bot's own
# @-mention out of the incoming text before handing it to the agent.
_MENTION_RE = re.compile(r"<@[^>]+>")

_THINKING = "_Thinking…_ :hourglass_flowing_sand:"
_EMPTY_PROMPT = "Ask me a question and I'll dig through the knowledge base. :mag:"
_ERROR = ":warning: Something went wrong while answering. Please try again."

# Friendly, present-tense labels for each tool so the live status reads like a
# teammate narrating their work rather than exposing internal tool names.
_TOOL_LABELS = {
    "search_artifacts": ("Searching the knowledge base", ":mag:"),
    "get_customer_bundle": ("Screening candidate accounts", ":card_index_dividers:"),
    "get_customer_evidence": ("Reading full customer evidence", ":page_facing_up:"),
    "list_customers": ("Listing matching accounts", ":clipboard:"),
    "get_artifact": ("Reading an artifact", ":paperclip:"),
    "run_sql": ("Querying the database", ":bar_chart:"),
}

# The agent replies in standard Markdown, but Slack renders its own "mrkdwn":
# bold is *single* asterisks, links are <url|text>, and there are no ATX headings.
# These patterns translate the common Markdown the model emits into mrkdwn so
# messages render cleanly instead of showing literal ``**`` and ``[](…)``.
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
_MD_BOLD_RE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__", re.DOTALL)
_MD_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_MD_BULLET_RE = re.compile(r"^(\s*)[-*+]\s+")


def _clean_text(text: str | None) -> str:
    """Remove @-mentions and surrounding whitespace from an incoming message."""
    return _MENTION_RE.sub("", text or "").strip()


def _tool_label(call: ToolCall) -> str:
    """A short 'what I'm doing now' line for a single tool call, e.g.
    ':page_facing_up: Reading full customer evidence for Acme Retail'."""
    label, icon = _TOOL_LABELS.get(call.name, ("Working", ":gear:"))
    names = call.args.get("customer_names")
    if isinstance(names, list) and names:
        shown = ", ".join(names[:3]) + (f" +{len(names) - 3} more" if len(names) > 3 else "")
        label = f"{label} for {shown}"
    return f"{icon} {label}"


def _progress(steps: list[str]) -> str:
    """Render the running status as a checklist: finished steps get a check, the
    most recent step shows a spinner so the message reads as actively in progress."""
    if not steps:
        return _THINKING
    lines = ["_Working on it…_"]
    last = len(steps) - 1
    for i, step in enumerate(steps):
        icon = ":hourglass_flowing_sand:" if i == last else ":white_check_mark:"
        lines.append(f"{icon} {step}")
    return "\n".join(lines)


def _to_mrkdwn(text: str) -> str:
    """Translate the agent's Markdown answer into Slack mrkdwn for clean rendering.

    Handles the constructs the model actually emits: ``[text](url)`` links,
    ``**bold**``/``__bold__`` (Slack bold is single ``*``), ``#`` headings
    (rendered as bold lines), and ``-``/``*``/``+`` bullets (rendered as ``•``).
    Inline/fenced ``code`` uses backticks in both dialects, so it's left as-is.
    """
    text = _MD_LINK_RE.sub(r"<\2|\1>", text)
    text = _MD_BOLD_RE.sub(lambda m: f"*{m.group(1) or m.group(2)}*", text)
    lines = []
    for line in text.split("\n"):
        heading = _MD_HEADING_RE.match(line)
        if heading:
            content = heading.group(1).strip()
            lines.append(f"*{content}*" if content else "")
        else:
            lines.append(_MD_BULLET_RE.sub(r"\1• ", line))
    return "\n".join(lines)


def create_app() -> App:
    """Build the Slack app with handlers bound to a single shared agent.

    The agent is constructed once and reused across conversations; per-thread
    isolation comes from the checkpointer keyed on ``thread_ts``. Slow agent
    runs happen on a background executor so event handlers ack within Slack's
    3-second window and multiple conversations progress in parallel.
    """
    app = App(token=os.environ["SLACK_BOT_TOKEN"])
    agent = build_agent()
    executor = ThreadPoolExecutor(max_workers=settings.slack_max_workers)

    def _answer(channel: str, thread_ts: str, question: str) -> None:
        placeholder = app.client.chat_postMessage(
            channel=channel, thread_ts=thread_ts, text=_THINKING
        )
        ts = placeholder["ts"]
        steps: list[str] = []
        answer = _ERROR
        try:
            for kind, payload in stream_turn(agent, question, thread_id=thread_ts):
                if kind == "tools":
                    steps.extend(_tool_label(call) for call in payload)
                    app.client.chat_update(channel=channel, ts=ts, text=_progress(steps))
                elif kind == "answer":
                    answer = payload or "I couldn't find an answer in the knowledge base."
        except Exception:
            logger.exception("Agent failed to answer (thread_ts=%s)", thread_ts)
            answer = _ERROR
        app.client.chat_update(channel=channel, ts=ts, text=_to_mrkdwn(answer))

    def _dispatch(event: dict, say) -> None:
        # Reply in a thread so channels stay tidy and each conversation is isolated.
        thread_ts = event.get("thread_ts") or event["ts"]
        question = _clean_text(event.get("text"))
        if not question:
            say(text=_EMPTY_PROMPT, thread_ts=thread_ts)
            return
        executor.submit(_answer, event["channel"], thread_ts, question)

    @app.event("app_mention")
    def handle_app_mention(event, say):
        """Someone @-mentioned the bot in a channel."""
        _dispatch(event, say)

    @app.event("message")
    def handle_message(event, say):
        """Direct messages to the bot. Ignore bot messages, edits, and subtypes."""
        if event.get("bot_id") or event.get("subtype"):
            return
        if event.get("channel_type") != "im":
            return
        _dispatch(event, say)

    return app


def main() -> None:
    app = create_app()
    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    logger.info("⚡️ Northstar Q&A bot is starting (Socket Mode)…")
    handler.start()


if __name__ == "__main__":
    main()
