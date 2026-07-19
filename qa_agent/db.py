"""Read-only SQLite access layer, guarded SQL, and query helpers.

Everything the agent can touch goes through this module. The connection is
opened read-only (``mode=ro`` + ``PRAGMA query_only``) so no tool — not even a
mis-generated SQL statement — can mutate the database.
"""
from __future__ import annotations

import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .config import settings

# Keywords that must never appear in an agent-authored SQL statement.
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|"
    r"pragma|vacuum|reindex|analyze|truncate)\b",
    re.IGNORECASE,
)
_COMMENT_LINE = re.compile(r"--[^\n]*")
_COMMENT_BLOCK = re.compile(r"/\*.*?\*/", re.DOTALL)
_FTS_SPECIAL = re.compile(r"[^\w\s]")


class ReadOnlyDB:
    """Thin wrapper around a read-only SQLite connection."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path or settings.db_path)
        if not self.path.exists():
            raise FileNotFoundError(f"Database not found: {self.path}")
        uri = f"file:{self.path}?mode=ro"
        # check_same_thread=False so a background worker can share the conn;
        # we serialize access with a lock since SQLite connections aren't
        # safe for concurrent use.
        self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA query_only = ON")
        self._lock = threading.Lock()

    def query(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]

    def query_one(self, sql: str, params: tuple | dict = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    # -- guarded free-form SQL -------------------------------------------------
    def run_guarded_select(self, sql: str, max_rows: int | None = None) -> list[dict[str, Any]]:
        """Validate and execute an agent-authored read-only SELECT."""
        max_rows = max_rows or settings.max_sql_rows
        safe_sql = _validate_select(sql, max_rows)
        return self.query(safe_sql)


def _validate_select(sql: str, max_rows: int) -> str:
    """Return a safe, single-statement SELECT or raise ValueError."""
    if max_rows < 1:
        raise ValueError("max_rows must be at least 1.")

    stripped = _COMMENT_BLOCK.sub(" ", sql)
    stripped = _COMMENT_LINE.sub(" ", stripped)
    stripped = stripped.strip().rstrip(";").strip()

    if not stripped:
        raise ValueError("Empty query.")
    if ";" in stripped:
        raise ValueError("Only a single statement is allowed (no ';').")

    low = stripped.lower()
    if not (low.startswith("select") or low.startswith("with")):
        raise ValueError("Only SELECT / WITH queries are allowed.")
    if _FORBIDDEN.search(stripped):
        raise ValueError("Query contains a forbidden (write/DDL) keyword.")

    return f"SELECT * FROM ({stripped}) AS _agent_query LIMIT {max_rows}"


def build_fts_match(query: str) -> str:
    """Turn a natural-language query into a safe FTS5 MATCH expression.

    Strips FTS operators, quotes each token, and ORs them so bm25 ranking
    surfaces documents matching the most terms first.
    """
    cleaned = _FTS_SPECIAL.sub(" ", query)
    tokens = [t for t in cleaned.split() if len(t) > 1]
    if not tokens:
        raise ValueError("Query has no usable search terms.")
    return " OR ".join(f'"{t}"' for t in tokens)


# ---------------------------------------------------------------------------
# Query helpers backing the purpose-built tools.
# ---------------------------------------------------------------------------

def search_artifacts(
    db: ReadOnlyDB,
    query: str,
    artifact_type: str | None = None,
    customer_name: str | None = None,
    k: int | None = None,
) -> list[dict[str, Any]]:
    k = k or settings.default_search_k
    match = build_fts_match(query)
    sql = [
        "SELECT a.artifact_id, a.title, a.summary, a.artifact_type,",
        "       c.name AS customer_name, a.created_at,",
        "       snippet(artifacts_fts, -1, '', '', ' … ', 12) AS snippet",
        "FROM artifacts_fts f",
        "JOIN artifacts a ON a.artifact_id = f.artifact_id",
        "LEFT JOIN customers c ON c.customer_id = a.customer_id",
        "WHERE artifacts_fts MATCH :match",
    ]
    params: dict[str, Any] = {"match": match, "k": k}
    if artifact_type:
        sql.append("AND a.artifact_type = :atype")
        params["atype"] = artifact_type
    if customer_name:
        sql.append("AND c.name LIKE :cust")
        params["cust"] = f"%{customer_name}%"
    sql.append("ORDER BY rank LIMIT :k")
    return db.query("\n".join(sql), params)


def get_customer_bundle(
    db: ReadOnlyDB,
    customer_name: str,
    *,
    include_artifact_content: bool = False,
) -> dict[str, Any] | None:
    customer = db.query_one(
        "SELECT * FROM customers WHERE name = :n COLLATE NOCASE",
        {"n": customer_name},
    )
    if not customer:
        escaped = (
            customer_name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        matches = db.query(
            "SELECT * FROM customers WHERE name LIKE :n ESCAPE '\\' COLLATE NOCASE "
            "ORDER BY name COLLATE NOCASE",
            {"n": f"%{escaped}%"},
        )
        if len(matches) > 1:
            names = ", ".join(match["name"] for match in matches)
            raise ValueError(f"Customer name '{customer_name}' is ambiguous; matches: {names}")
        customer = matches[0] if matches else None
    if not customer:
        return None
    scenario = db.query_one(
        "SELECT * FROM scenarios WHERE scenario_id = :s",
        {"s": customer["scenario_id"]},
    )
    implementation = db.query_one(
        "SELECT * FROM implementations WHERE customer_id = :c",
        {"c": customer["customer_id"]},
    )
    artifact_columns = "artifact_id, artifact_type, title, summary, created_at"
    if include_artifact_content:
        artifact_columns += ", content_text, metadata_json"
    artifacts = db.query(
        f"SELECT {artifact_columns} FROM artifacts "
        "WHERE customer_id = :c ORDER BY created_at",
        {"c": customer["customer_id"]},
    )
    return {
        "customer": customer,
        "scenario": scenario,
        "implementation": implementation,
        "artifacts": artifacts,
    }


def list_customers(
    db: ReadOnlyDB,
    region: str | None = None,
    country: str | None = None,
    account_health: str | None = None,
    product: str | None = None,
    competitor: str | None = None,
    pain_point: str | None = None,
    trigger_event: str | None = None,
) -> list[dict[str, Any]]:
    sql = [
        "SELECT c.customer_id, c.name, c.region, c.country, c.account_health, c.crm_stage,",
        "       c.size_band, p.name AS primary_product,",
        "       comp.name AS primary_competitor, comp.segment AS competitor_segment,",
        "       comp.pricing_position AS competitor_pricing_position,",
        "       s.trigger_event, s.pain_point, s.scenario_summary,",
        "       i.status AS implementation_status, i.scope_summary, i.risks_json",
        "FROM customers c",
        "JOIN scenarios s ON s.scenario_id = c.scenario_id",
        "JOIN products p ON p.product_id = s.primary_product_id",
        "JOIN competitors comp ON comp.competitor_id = s.primary_competitor_id",
        "JOIN implementations i ON i.customer_id = c.customer_id",
        "WHERE 1=1",
    ]
    params: dict[str, Any] = {}
    for col, val, key in [
        ("c.region", region, "region"),
        ("c.country", country, "country"),
        ("c.account_health", account_health, "health"),
        ("p.name", product, "product"),
        ("comp.name", competitor, "competitor"),
        ("s.pain_point", pain_point, "pain_point"),
        ("s.trigger_event", trigger_event, "trigger_event"),
    ]:
        if val:
            sql.append(f"AND {col} LIKE :{key}")
            params[key] = f"%{val}%"
    sql.append("ORDER BY c.name")
    customers = db.query("\n".join(sql), params)

    for customer in customers:
        customer["artifacts"] = db.query(
            "SELECT artifact_id, artifact_type, title, summary, created_at "
            "FROM artifacts WHERE customer_id = :c ORDER BY created_at",
            {"c": customer["customer_id"]},
        )

    return customers


_DISTINCT_SQL = {
    "region": "SELECT DISTINCT region AS v FROM customers WHERE region IS NOT NULL ORDER BY 1",
    "country": "SELECT DISTINCT country AS v FROM customers WHERE country IS NOT NULL ORDER BY 1",
    "account_health": "SELECT DISTINCT account_health AS v FROM customers WHERE account_health IS NOT NULL ORDER BY 1",
    "pain_point": "SELECT DISTINCT pain_point AS v FROM scenarios WHERE pain_point IS NOT NULL ORDER BY 1",
    "trigger_event": "SELECT DISTINCT trigger_event AS v FROM scenarios WHERE trigger_event IS NOT NULL ORDER BY 1",
}


def distinct_values(db: ReadOnlyDB, key: str) -> list[str]:
    """Return the distinct vocabulary of a low-cardinality categorical column."""
    sql = _DISTINCT_SQL.get(key)
    if not sql:
        return []
    return [row["v"] for row in db.query(sql)]


def get_artifact(db: ReadOnlyDB, artifact_id: str) -> dict[str, Any] | None:
    return db.query_one(
        "SELECT a.artifact_id, a.artifact_type, a.title, a.created_at, a.summary,"
        " a.content_text, a.metadata_json, c.name AS customer_name "
        "FROM artifacts a LEFT JOIN customers c ON c.customer_id = a.customer_id "
        "WHERE a.artifact_id = :id",
        {"id": artifact_id},
    )


SCHEMA_OVERVIEW = """\
Tables (all lowercase, read-only):
- company_profile(company_id, name, category, mission, ideal_customer_profile, ...)
- products(product_id, name, category, description, features_json, ...)  [4 rows]
- competitors(competitor_id, name, segment, description, pricing_position,
  strengths_json, weaknesses_json)  [8 rows]
- employees(employee_id, full_name, email, title, department, region, ...)  [23]
- scenarios(scenario_id, industry, region, company_size_band, primary_product_id,
  secondary_product_id, primary_competitor_id, trigger_event, pain_point,
  scenario_summary, status)  [50]
- customers(customer_id, scenario_id, name, industry, subindustry, region,
  country, size_band, employee_count, crm_stage, account_health,
  primary_contact_name, primary_contact_email, notes)  [50]
- implementations(implementation_id, scenario_id, customer_id, product_id,
  deployment_model, status, kickoff_date, go_live_date, contract_value,
  scope_summary, success_metrics_json, risks_json)  [50]
- artifacts(artifact_id, scenario_id, customer_id, product_id, competitor_id,
  artifact_type, title, created_at, summary, content_text, metadata_json)  [250]
  artifact_type in (customer_call, competitor_research, internal_document,
  internal_communication, support_ticket)
- artifacts_fts: FTS5(title, summary, content_text) over artifacts.

Model of the world: 1 scenario == 1 customer == 1 implementation, and each
scenario has exactly 5 artifacts (one per type). Dates are ISO strings
(YYYY-MM-DD), so lexical comparison works for date filters.

Classifying / cohorting accounts: several columns are low-cardinality categoricals
shared across accounts, so grouping on them is far more reliable than re-reading
free text. The most useful are scenarios.pain_point and scenarios.trigger_event
(each has a small fixed set of recurring values), customers.account_health and
customers.region, and competitors.segment / competitors.pricing_position (which
encode how cheap/tactical a competitor is). Because these are fixed vocabularies,
run SELECT DISTINCT on the relevant column first to learn its exact values, then
map the user's wording to one of them and filter / GROUP BY — never guess a literal.
Join customers -> scenarios -> competitors to reason about which accounts face a
cheaper or more tactical competitor.
"""
