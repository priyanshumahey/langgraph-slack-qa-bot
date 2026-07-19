"""LangChain tools exposed to the agent.

Five purpose-built read tools plus one guarded free-form SELECT tool. All
access goes through a single read-only ``ReadOnlyDB`` instance.
"""
from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import tool

from . import db as dbmod
from .config import settings

_DB = dbmod.ReadOnlyDB(settings.db_path)


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


_MAX_SEARCH_RESULTS = 12


@tool
def search_artifacts(
    queries: str | list[str],
    artifact_type: str | None = None,
    customer_name: str | None = None,
) -> str:
    """Keyword (FTS5) search over calls, tickets, docs, comms, and competitor
    research. This is the default, high-precision discovery tool: it matches the
    exact terms in your queries. Returns lightweight artifact-level hits (id, title,
    summary, type, customer) — NOT full text; call get_artifact for full content.

    Pass MULTIPLE query strings in one call to cover several angles at once (e.g.
    ["onboarding delays", "integration errors", "expansion blocker"]) instead of
    searching repeatedly. Keep the list tight and non-redundant — 2-4 focused
    queries, each a distinct concept. Artifacts matching more of your queries are
    ranked first.

    If none of the queries match any keywords, broaden the terms or use
    list_customers / run_sql for structured lookups.

    Args:
        queries: One or more keyword queries, e.g. ["billing dispute", "SLA breach"].
        artifact_type: Optional filter — one of customer_call, competitor_research,
            internal_document, internal_communication, support_ticket.
        customer_name: Optional customer-name substring to scope the search.
    """
    if isinstance(queries, str):
        queries = [queries]
    queries = [q for q in queries if q and q.strip()]
    if not queries:
        return _json({"error": "Provide at least one non-empty query string."})

    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for query in queries:
        try:
            rows = dbmod.search_artifacts(_DB, query, artifact_type, customer_name)
        except ValueError:
            continue
        for rank, row in enumerate(rows):
            aid = row["artifact_id"]
            if aid not in merged:
                row["retrieval_source"] = "fts"
                row["matched_queries"] = [query]
                row["_best_rank"] = rank
                merged[aid] = row
                order.append(aid)
            else:
                merged[aid]["matched_queries"].append(query)
                merged[aid]["_best_rank"] = min(merged[aid]["_best_rank"], rank)

    if merged:
        # Rank artifacts matching the most queries first, then by best per-query rank.
        results = sorted(
            merged.values(),
            key=lambda r: (-len(r["matched_queries"]), r["_best_rank"]),
        )[:_MAX_SEARCH_RESULTS]
        for row in results:
            row.pop("_best_rank", None)
        return _json(
            {"count": len(results), "mode": "fts", "queries": queries, "results": results}
        )

    # No lexical hits on any query.
    return _json(
        {
            "count": 0,
            "mode": "fts",
            "results": [],
            "note": "No keyword matches. Try broader or alternative terms, or use "
            "list_customers / run_sql for structured lookups.",
        }
    )


@tool
def get_customer_bundle(customer_names: list[str]) -> str:
    """Fetch lightweight bundles for ONE OR MORE customers in a single call: each
    customer, its scenario, implementation, and summaries of its 5 artifacts. Pass
    EVERY candidate you want to screen at once (e.g. all comparison/ranking
    candidates) so screening is one call, not one per customer. For a final answer
    about the selected customer(s), use get_customer_evidence. Partial names must
    identify one customer; ambiguous names return the matching candidates to retry.

    Args:
        customer_names: One or more full/partial customer names, e.g.
            ["Acme Retail", "Globex Systems", "Initech"].
    """
    results, missing = [], []
    ambiguous: dict[str, str] = {}
    for name in customer_names:
        try:
            bundle = dbmod.get_customer_bundle(_DB, name)
        except ValueError as exc:
            ambiguous[name] = str(exc)
            continue
        (results if bundle else missing).append(bundle if bundle else name)
    payload: dict[str, Any] = {"count": len(results), "customers": results}
    if missing:
        payload["not_found"] = missing
    if ambiguous:
        payload["ambiguous"] = ambiguous
    return _json(payload)


@tool
def get_customer_evidence(customer_names: list[str]) -> str:
    """Fetch the complete evidence package for ONE OR MORE named/selected customers:
    each customer, scenario, implementation, and full text + metadata of all 5
    artifacts. Use directly for a question scoped to specific customer(s), or after a
    comparison narrows candidates to the finalist(s) — pass all finalists at once.
    This already returns every artifact in full: do NOT call it twice for the same
    customer, and do NOT call get_artifact/get_customer_bundle for a customer already
    returned here. Partial names must identify one customer; ambiguous names return
    the matching candidates to retry.

    Args:
        customer_names: One or more full/partial customer names, e.g.
            ["Acme Retail"] or ["Globex Systems", "Initech"].
    """
    results, missing = [], []
    ambiguous: dict[str, str] = {}
    for name in customer_names:
        try:
            bundle = dbmod.get_customer_bundle(_DB, name, include_artifact_content=True)
        except ValueError as exc:
            ambiguous[name] = str(exc)
            continue
        (results if bundle else missing).append(bundle if bundle else name)
    payload: dict[str, Any] = {"count": len(results), "customers": results}
    if missing:
        payload["not_found"] = missing
    if ambiguous:
        payload["ambiguous"] = ambiguous
    return _json(payload)


@tool
def list_customers(
    region: str | None = None,
    country: str | None = None,
    account_health: str | None = None,
    product: str | None = None,
    competitor: str | None = None,
    pain_point: str | None = None,
    trigger_event: str | None = None,
) -> str:
    """Fetch a customer cohort filtered by structured attributes. Use for cohort,
    classification, and comparison questions (e.g. "all accounts in a given region",
    "customers at risk", "accounts sharing a pain point"). Each
    result includes account attributes, scenario trigger/pain point, competitor
    positioning, implementation context, and compact summaries of all 5 artifacts.
    This is usually enough to enumerate and classify the complete cohort in ONE
    call — prefer it over run_sql for attribute-based "which accounts" questions.

    pain_point and trigger_event are low-cardinality categoricals that directly
    classify the problem type and its root cause, so grouping accounts that share a
    pain_point or trigger_event is reliable. If a filter matches nothing, the response lists the
    exact available values for that column so you can retry — no separate
    SELECT DISTINCT call needed.

    Args:
        region: a customer region name, e.g. "Nordics" or "ANZ".
        country: e.g. "United States", "Canada", "Sweden".
        account_health: e.g. "at risk", "expanding", "watch list", "recovering".
        product: primary product name substring.
        competitor: primary competitor name substring.
        pain_point: scenario pain-point substring (problem type).
        trigger_event: scenario trigger-event substring (root cause).
    """
    rows = dbmod.list_customers(
        _DB, region, country, account_health, product, competitor, pain_point, trigger_event
    )
    payload: dict[str, Any] = {"count": len(rows), "customers": rows}
    if not rows:
        applied = {
            "region": region,
            "country": country,
            "account_health": account_health,
            "pain_point": pain_point,
            "trigger_event": trigger_event,
        }
        hints = {k: dbmod.distinct_values(_DB, k) for k, v in applied.items() if v}
        if hints:
            payload["available_values"] = hints
            payload["note"] = (
                "No rows matched. Retry using one of the exact available_values below."
            )
    return _json(payload)


@tool
def get_artifact(artifact_id: str) -> str:
    """Fetch the FULL content of one artifact by id (content_text + metadata_json).
    Use this to read exact details — verbatim commands, dates, field mappings — after
    a search or bundle call surfaces a relevant artifact_id.

    Args:
        artifact_id: The artifact_id from a prior search/bundle result.
    """
    row = dbmod.get_artifact(_DB, artifact_id)
    if not row:
        return _json({"error": f"No artifact with id '{artifact_id}'."})
    return _json(row)


@tool
def run_sql(query: str) -> str:
    """Run a read-only SQL SELECT against the database for ad-hoc joins/aggregations
    the other tools don't cover (ranking, cross-account counts, date filters). Only a
    single SELECT/WITH statement is allowed; writes/DDL are rejected and results are
    capped. See the schema in your system prompt. Prefer the purpose-built tools when
    they fit; reach for this for genuinely custom queries.

    Args:
        query: A single SELECT (or WITH ... SELECT) statement.
    """
    try:
        rows = _DB.run_guarded_select(query)
    except ValueError as e:
        return _json({"error": str(e)})
    except Exception as e:  # sqlite errors -> feedback so the agent can retry
        return _json({"error": f"SQL error: {e}"})
    result: dict[str, Any] = {"count": len(rows), "rows": rows}
    if not rows:
        result["note"] = (
            "0 rows. If you filtered on a categorical column, run "
            "SELECT DISTINCT <column> to confirm its exact values; dates are ISO "
            "strings (YYYY-MM-DD)."
        )
    return _json(result)


TOOLS = [
    search_artifacts,
    get_customer_bundle,
    get_customer_evidence,
    list_customers,
    get_artifact,
    run_sql,
]
