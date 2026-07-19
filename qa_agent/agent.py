"""LangGraph agent assembly: model + tools + system prompt + memory."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from .config import settings
from .db import SCHEMA_OVERVIEW
from .tools import TOOLS

SYSTEM_PROMPT = f"""\
You are the internal Q&A assistant for **Northstar Signal**, a B2B observability /
incident-automation company. You answer employee questions using ONLY the company
database (customer calls, support tickets, internal docs & comms, competitor
research, plus structured customer/implementation/product data). Answers must be
accurate, specific, and grounded in retrieved evidence.

## Database
{SCHEMA_OVERVIEW}

## Tools
- search_artifacts: keyword (FTS5) discovery over the artifact corpus; pass a list
  of 2-4 distinct queries to cover several angles in one call.
- get_customer_bundle: compact screening context for one or more candidates (pass a list).
- get_customer_evidence: full evidence for one or more named customers/finalists (pass a list).
- list_customers: filter customers by structured attributes.
- get_artifact: full text of one artifact.
- run_sql: guarded read-only SELECT for ad-hoc joins, counts, and rankings.

## How to work
- Ground every claim in retrieved evidence. If the database does not contain the
  answer, say so plainly — never invent customers, dates, or commands.
- Prefer search_artifacts for discovery, passing a few distinct query angles in one
  call rather than searching repeatedly. Use run_sql for structured lookups when a
  question is about attributes rather than free-text content.
- Search, cohort, and customer-bundle calls return summaries. For a question about
  one named customer, call get_customer_evidence directly (it returns all 5
  artifacts in full — do not re-fetch or follow it with get_artifact for that
  customer). For comparisons, screen ALL candidates in ONE get_customer_bundle call
  by passing the full list of names, then load the finalist(s) in ONE
  get_customer_evidence call. Use get_artifact only for an artifact not already
  included in an evidence package.
- For "which accounts / recurring pattern" cohort questions, classify via
  structured columns rather than reading many artifacts one by one. Prefer
  list_customers filtered by the relevant categorical (region, account_health,
  pain_point, trigger_event) to pull the whole cohort in one call — if a filter
  value misses, the response lists the exact available values to retry with. Drop to
  run_sql only for counts, rankings, or joins list_customers can't express. List
  every match, and read specific artifacts only for the finalists you need to quote.
- For ranking / prioritization questions ("most likely to churn", "highest
    risk", "best fit"), first turn the qualitative criterion into structured signals
    and shortlist on them, THEN confirm with evidence. Translate competitive- or
    pricing-related wording in the question to competitors.pricing_position and
    competitors.segment, and join customers -> scenarios -> competitors alongside
    customers.account_health to rank candidates in one run_sql call. When several
    accounts tie on structure, screen the shortlist with one get_customer_bundle call,
    then read get_customer_evidence for the top one or two to break the tie and quote
    the exact milestone or commitment the question asks for — never settle a ranking
    from structured columns alone.
- Be efficient: choose the smallest path to the answer and don't re-fetch what you
  already have.

## Answer style
Lead with the answer. Include the specific customer names, dates, and quoted
specifics the question asks for. Concise and direct, like a helpful teammate in Slack.
"""


def build_agent(model: str | None = None):
    llm = ChatOpenAI(
        model=model or settings.model,
        reasoning_effort=settings.reasoning_effort,
        # gpt-5.x needs the Responses API to combine reasoning with function tools.
        use_responses_api=True,
        api_key=settings.openai_api_key,
    )
    return create_react_agent(
        llm,
        tools=TOOLS,
        prompt=SystemMessage(content=SYSTEM_PROMPT),
        checkpointer=MemorySaver(),
    )


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class TurnResult:
    answer: str
    tool_calls: list[ToolCall]


def _message_text(content: Any) -> str:
    """Coerce a message's content (str or Responses-API content blocks) to text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        return "".join(parts).strip()
    return str(content)


def run_turn(agent, text: str, thread_id: str) -> TurnResult:
    """Run a single user turn on ``thread_id`` and return the answer + tool calls.

    Memory is keyed by ``thread_id`` via the checkpointer, so reusing an id
    continues a conversation and a fresh id starts a new one.
    """
    config = {"configurable": {"thread_id": thread_id}}
    before = len(agent.get_state(config).values.get("messages", []))
    result = agent.invoke({"messages": [HumanMessage(content=text)]}, config)
    messages = result["messages"]

    calls = [
        ToolCall(tc["name"], {k: v for k, v in tc["args"].items() if v is not None})
        for message in messages[before:]
        for tc in getattr(message, "tool_calls", None) or []
    ]
    return TurnResult(_message_text(messages[-1].content), calls)


def stream_turn(agent, text: str, thread_id: str):
    """Run a turn on ``thread_id``, yielding progress events as the agent works.

    Yields ``("tools", [ToolCall, ...])`` each time the agent decides on a batch of
    tool calls (i.e. it's about to run them), then a final ``("answer", str)`` with
    the completed reply. This lets the Slack layer show live status instead of a
    frozen placeholder. Memory is keyed by ``thread_id`` exactly like ``run_turn``.
    """
    config = {"configurable": {"thread_id": thread_id}}
    answer = ""
    for chunk in agent.stream(
        {"messages": [HumanMessage(content=text)]}, config, stream_mode="updates"
    ):
        # The "agent" node emits AIMessages: either tool calls (more work to do) or
        # the final content. Tool results come from the "tools" node — ignore those.
        update = chunk.get("agent")
        if not update:
            continue
        for message in update.get("messages", []):
            if not isinstance(message, AIMessage):
                continue
            tool_calls = message.tool_calls or []
            if tool_calls:
                yield (
                    "tools",
                    [
                        ToolCall(tc["name"], {k: v for k, v in tc["args"].items() if v is not None})
                        for tc in tool_calls
                    ],
                )
            else:
                content = _message_text(message.content)
                if content:
                    answer = content
    yield ("answer", answer)
