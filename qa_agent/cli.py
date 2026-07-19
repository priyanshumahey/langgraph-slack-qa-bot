"""CLI for chatting with the agent and inspecting tool usage.

Usage:
    uv run qa "which accounts are most at risk of churn this quarter?"
    uv run qa            # interactive multi-turn session
"""
from __future__ import annotations

import sys
import uuid

from .agent import build_agent, run_turn


def _run_turn(agent, text: str, thread_id: str) -> str:
    result = run_turn(agent, text, thread_id)
    for call in result.tool_calls:
        print(f"  \u2192 {call.name}({call.args})")
    if result.tool_calls:
        print(f"  [{len(result.tool_calls)} tool call(s)]")
    return result.answer


def main() -> None:
    agent = build_agent()
    thread_id = str(uuid.uuid4())

    args = sys.argv[1:]
    if args:
        question = " ".join(args)
        print(_run_turn(agent, question, thread_id))
        return

    print("Northstar Q&A agent — interactive. Ctrl-C or 'exit' to quit.\n")
    while True:
        try:
            question = input("you > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if question.lower() in {"exit", "quit"}:
            break
        if not question:
            continue
        answer = _run_turn(agent, question, thread_id)
        print(f"\nbot > {answer}\n")


if __name__ == "__main__":
    main()
