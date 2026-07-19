"""Golden-dataset eval harness.

Runs each case in :mod:`qa_agent.eval_cases` through the agent on a fresh
conversation, grades the answer's factual correctness with an LLM judge, and
tracks the tool-call budget. Run with ``uv run qa-eval``.
"""
from __future__ import annotations

import json
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from .agent import _message_text, build_agent, run_turn
from .config import settings
from .eval_cases import CASES

# Target from the design: aim for <=3 tool calls, hard budget of 5.
TOOL_BUDGET = 5

_JUDGE_SYSTEM = """\
You grade a Q&A bot's answer against a reference answer for FACTUAL correctness only.
Ignore style, phrasing, length, and extra correct detail. Focus on whether the bot's
answer states the same facts as the reference and contains every required term.

You receive JSON with: question, reference_answer, must_include (terms that must all
appear, case-insensitive), and bot_answer.

Score from 0.0 to 1.0:
- 1.0: all key facts from the reference are correct and present, and every
  must_include term (or a clear equivalent) appears. No contradicting facts.
- Partial (0.1-0.9): some key facts correct but others missing, vague, or wrong.
- 0.0: wrong, ungrounded, or refuses to answer.
A missing or contradicted must_include term should meaningfully lower the score.

Respond with ONLY a JSON object:
{"score": <float 0..1>, "missing": [<absent required facts/terms>], "reasoning": "<one sentence>"}
"""


@dataclass(frozen=True)
class CaseResult:
    id: str
    score: float
    tool_calls: int
    terms_hit: int
    terms_total: int
    answer: str
    missing: list[str]
    tools: list[str] = field(default_factory=list)
    reasoning: str = ""

    @property
    def within_budget(self) -> bool:
        return self.tool_calls <= TOOL_BUDGET

    @property
    def passed(self) -> bool:
        return self.score >= 0.7


def _judge_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=settings.judge_model,
        reasoning_effort="low",
        use_responses_api=True,
        api_key=settings.openai_api_key,
    )


def _parse_verdict(text: str) -> dict:
    """Extract the judge's JSON verdict, tolerating code fences or stray prose."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return {"score": 0.0, "missing": [], "reasoning": f"unparseable: {text[:120]}"}
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return {"score": 0.0, "missing": [], "reasoning": f"unparseable: {text[:120]}"}


def _grade(agent, judge, case: dict) -> CaseResult:
    result = run_turn(agent, case["question"], thread_id=str(uuid.uuid4()))
    verdict = _parse_verdict(
        _message_text(
            judge.invoke(
                [
                    SystemMessage(content=_JUDGE_SYSTEM),
                    HumanMessage(
                        content=json.dumps(
                            {
                                "question": case["question"],
                                "reference_answer": case["expected"],
                                "must_include": case["must_include"],
                                "bot_answer": result.answer,
                            },
                            ensure_ascii=False,
                        )
                    ),
                ]
            ).content
        )
    )
    terms = case["must_include"]
    lowered = result.answer.lower()
    return CaseResult(
        id=case["id"],
        score=float(verdict.get("score", 0.0)),
        tool_calls=len(result.tool_calls),
        terms_hit=sum(term.lower() in lowered for term in terms),
        terms_total=len(terms),
        answer=result.answer,
        missing=list(verdict.get("missing", [])),
        tools=[call.name for call in result.tool_calls],
        reasoning=str(verdict.get("reasoning", "")),
    )


def _print_report(results: list[CaseResult]) -> None:
    print(f"\n{'case':<28} {'score':>5} {'tools':>5} {'terms':>6}  {'budget':<6}")
    print("-" * 60)
    for r in results:
        flag = "ok" if r.within_budget else "OVER"
        print(
            f"{r.id:<28} {r.score:>5.2f} {r.tool_calls:>5} "
            f"{r.terms_hit:>2}/{r.terms_total:<3} {flag:<6}"
        )
        if not r.passed:
            print(f"    tools: {r.tools}")
            print(f"    judge: {r.reasoning}")
        if r.missing:
            print(f"    missing: {', '.join(map(str, r.missing))}")

    n = len(results)
    avg_score = sum(r.score for r in results) / n
    avg_tools = sum(r.tool_calls for r in results) / n
    within = sum(r.within_budget for r in results)
    passed = sum(r.passed for r in results)
    print("-" * 60)
    print(
        f"{n} cases | avg score {avg_score:.2f} | passed (>=0.70) {passed}/{n} | "
        f"avg tools {avg_tools:.1f} | within budget {within}/{n}"
    )


def main() -> None:
    # Optional CLI args select cases by id prefix, e.g. `qa-eval easy_2 hard_1`.
    selectors = sys.argv[1:]
    cases = [
        c for c in CASES
        if not selectors or any(c["id"].startswith(s) for s in selectors)
    ]
    if not cases:
        print(f"No cases match {selectors}. Available: {[c['id'] for c in CASES]}")
        return

    agent = build_agent()
    judge = _judge_llm()
    results: list[CaseResult] = []
    with ThreadPoolExecutor(max_workers=settings.eval_concurrency) as pool:
        futures = [pool.submit(_grade, agent, judge, case) for case in cases]
        for future in as_completed(futures):
            results.append(future.result())
    results.sort(key=lambda r: r.id)
    _print_report(results)


if __name__ == "__main__":
    main()
