"""Golden eval dataset.

Each case pairs a question with the ``expected`` answer and ``must_include``
substrings (lowercased) that a correct answer must contain.
"""

CASES = [
    {
        "id": "easy_1_blueharbor_proof",
        "question": (
            "which customer's issue started after the 2026-02-20 taxonomy rollout, "
            "and what proof plan did we propose to get them comfortable with renewal?"
        ),
        "expected": (
            "BlueHarbor Logistics. Northstar proposed a 7-10 business day "
            "proof-of-fix: update index weighting, add a taxonomy mapping layer, and "
            "run an A/B test on the top 20 saved searches, with success defined as "
            "top-5 correct hit rate of at least 80 percent on prioritized queries."
        ),
        "must_include": ["blueharbor", "80", "a/b", "saved search"],
    },
    {
        "id": "easy_2_verdant_bay_patch",
        "question": (
            "for Verdant Bay, what's the approved live patch window, and exactly how "
            "do we roll back if the validation checks fail?"
        ),
        "expected": (
            "The approved live patch window is 2026-03-24 from 02:00 to 04:00 local "
            "time. If validation fails, run `orchestrator rollback --target "
            "ruleset=<prior_sha>`, which restores the prior ruleset and replays the "
            "invalidation hook."
        ),
        "must_include": ["2026-03-24", "orchestrator rollback", "ruleset"],
    },
    {
        "id": "easy_3_mapleharvest_quebec",
        "question": (
            "in the MapleHarvest Quebec pilot, what temporary field mappings are we "
            "planning in the router transform, and what is the March 23 workshop "
            "supposed to produce?"
        ),
        "expected": (
            "The temporary transform maps txn_id to transaction_id and total_amount "
            "to amount_cents, coerces string values to integers, and preserves "
            "store_id and register_id. The 2026-03-23 workshop should agree the "
            "canonical schema, define alias mappings and producer migration "
            "milestones, and produce a signed schema document to upload to SI-SCHEMA-REG."
        ),
        "must_include": ["txn_id", "transaction_id", "amount_cents", "si-schema-reg"],
    },
    {
        "id": "easy_4_aureum_scim",
        "question": (
            "what SCIM fields were conflicting at Aureum, and what fast fix did Jin "
            "propose so we don't have to wait on Okta change control?"
        ),
        "expected": (
            "Aureum was sending both department and businessUnit variants. Jin's fast "
            "fix was a hot-reloadable Signal Ingest preprocessing rule to normalize "
            "those attributes into one canonical field, plus SCIM tracing to see where "
            "approval latency is happening."
        ),
        "must_include": ["department", "businessunit", "signal ingest", "normalize"],
    },
    {
        "id": "hard_1_defect_risk",
        "question": (
            "which customer looks most likely to defect to a cheaper tactical "
            "competitor if we miss the next promised milestone, and what exactly is "
            "that milestone?"
        ),
        "expected": (
            "BlueHarbor Logistics — the clearest cheaper tactical competitor risk "
            "because NoiseGuard is framed as a low-cost, tactical dedupe layer. The "
            "next milestone is the 7-10 business day proof-of-fix for search "
            "relevance: BlueHarbor sends schema export and 14 days of query logs by "
            "2026-03-19, Northstar starts the A/B test on 2026-03-22, success = top-5 "
            "correct hit rate >= 80 percent for the top 20 saved searches with no "
            "suppression regression."
        ),
        "must_include": ["blueharbor", "noiseguard", "80"],
    },
    {
        "id": "hard_2_event_nexus_split",
        "question": (
            "among the North America West Event Nexus accounts, which ones are really "
            "dealing with taxonomy/search semantics problems versus duplicate-action "
            "problems?"
        ),
        "expected": (
            "Taxonomy/search semantics group: Arcadia Cloudworks, BlueHarbor "
            "Logistics, CedarWind Renewables, HelioFab Systems, Pacific Health "
            "Network, Pioneer Freight Solutions. Duplicate-action group: Helix "
            "Assemblies Inc., LedgerBright Analytics, LedgerPeak Software, MedLogix "
            "Distribution, Peregrine Logistics Group, Pioneer Grid Retail LLC."
        ),
        "must_include": ["arcadia", "blueharbor", "cedarwind", "heliofab", "ledgerbright", "medlogix"],
    },
    {
        "id": "hard_3_canada_bypass",
        "question": (
            "do we have a recurring Canada approval-bypass pattern across accounts, "
            "or is MapleBridge basically a one-off? Give me the customer names and the "
            "shared failure pattern in plain English."
        ),
        "expected": (
            "It is a recurring pattern, not a one-off. Accounts: MapleBridge "
            "Insurance, City of Verdant Bay, Maple Regional Transit Authority, MapleBay "
            "Marketplace, MapleFork Franchise Systems, MaplePath Career Institute, "
            "MapleWest Bank. Shared pattern: after migration from older workflow "
            "systems, bad precedence metadata, stale caches, field alias mismatches, or "
            "delayed schema propagation cause global/country-default rules to win when "
            "province/city/Canada-specific approval rules should win — so approvals get "
            "bypassed, denied, stuck, or misrouted, with incomplete audit trails."
        ),
        "must_include": ["maplebridge", "recurring", "verdant bay", "maplewest"],
    },
]
