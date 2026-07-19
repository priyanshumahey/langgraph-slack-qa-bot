"""Configuration loaded from environment / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DB_DIR = ROOT / "database"
DEFAULT_DB = DB_DIR / "synthetic_startup.sqlite"


@dataclass(frozen=True)
class Settings:
    db_path: Path = Path(os.getenv("DB_PATH", str(DEFAULT_DB)))
    # gpt-5.4 is a reasoning model: no temperature, controlled via reasoning_effort.
    model: str = os.getenv("MODEL", "gpt-5.4")
    # Cheaper/faster model for grading eval answers.
    judge_model: str = os.getenv("JUDGE_MODEL", "gpt-5.4-mini")
    # Reasoning effort for the agent: none|low|medium|high|xhigh|max.
    reasoning_effort: str = os.getenv("REASONING_EFFORT", "medium")
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY")
    # Upper bound on rows returned by the guarded SQL tool.
    max_sql_rows: int = int(os.getenv("MAX_SQL_ROWS", "50"))
    # Default number of hits returned by search_artifacts.
    default_search_k: int = int(os.getenv("SEARCH_K", "6"))
    # Slack: how many questions to answer concurrently in the background.
    slack_max_workers: int = int(os.getenv("SLACK_MAX_WORKERS", "4"))
    # Evals: how many cases to grade concurrently.
    eval_concurrency: int = int(os.getenv("EVAL_CONCURRENCY", "3"))


settings = Settings()
