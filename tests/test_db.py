import sqlite3
import tempfile
import unittest
from pathlib import Path

from qa_agent.db import ReadOnlyDB, _validate_select, get_customer_bundle


class GuardedSelectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE numbers (value INTEGER)")
        self.db.executemany(
            "INSERT INTO numbers (value) VALUES (?)",
            [(value,) for value in range(10)],
        )

    def tearDown(self) -> None:
        self.db.close()

    def run_query(self, query: str, max_rows: int = 3) -> list[tuple[int]]:
        return self.db.execute(_validate_select(query, max_rows)).fetchall()

    def test_adds_outer_row_cap(self) -> None:
        self.assertEqual(len(self.run_query("SELECT value FROM numbers")), 3)

    def test_caps_large_inner_limit(self) -> None:
        self.assertEqual(
            len(self.run_query("SELECT value FROM numbers LIMIT 1000000")),
            3,
        )

    def test_caps_unlimited_inner_query(self) -> None:
        self.assertEqual(len(self.run_query("SELECT value FROM numbers LIMIT -1")), 3)

    def test_preserves_smaller_inner_limit(self) -> None:
        self.assertEqual(len(self.run_query("SELECT value FROM numbers LIMIT 2")), 2)

    def test_rejects_non_positive_cap(self) -> None:
        with self.assertRaisesRegex(ValueError, "at least 1"):
            _validate_select("SELECT value FROM numbers", 0)


class CustomerLookupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        path = Path(self.temp_dir.name) / "customers.sqlite"
        connection = sqlite3.connect(path)
        connection.executescript(
            """
            CREATE TABLE customers (
                customer_id TEXT PRIMARY KEY,
                scenario_id TEXT NOT NULL,
                name TEXT NOT NULL
            );
            CREATE TABLE scenarios (scenario_id TEXT PRIMARY KEY);
            CREATE TABLE implementations (customer_id TEXT PRIMARY KEY);
            CREATE TABLE artifacts (
                artifact_id TEXT,
                customer_id TEXT,
                artifact_type TEXT,
                title TEXT,
                summary TEXT,
                created_at TEXT,
                content_text TEXT,
                metadata_json TEXT
            );
            """
        )
        customers = [
            ("c1", "s1", "Acme Retail"),
            ("c2", "s2", "Acme Logistics"),
            ("c3", "s3", "Globex Systems"),
            ("c4", "s4", "Percent % Labs"),
        ]
        connection.executemany("INSERT INTO customers VALUES (?, ?, ?)", customers)
        connection.executemany(
            "INSERT INTO scenarios VALUES (?)",
            [(scenario_id,) for _, scenario_id, _ in customers],
        )
        connection.executemany(
            "INSERT INTO implementations VALUES (?)",
            [(customer_id,) for customer_id, _, _ in customers],
        )
        connection.commit()
        connection.close()
        self.db = ReadOnlyDB(path)

    def tearDown(self) -> None:
        self.db._conn.close()
        self.temp_dir.cleanup()

    def test_exact_name_wins_even_when_prefix_is_ambiguous(self) -> None:
        bundle = get_customer_bundle(self.db, "Acme Retail")
        self.assertEqual(bundle["customer"]["name"], "Acme Retail")

    def test_unique_partial_name_resolves(self) -> None:
        bundle = get_customer_bundle(self.db, "Globex")
        self.assertEqual(bundle["customer"]["name"], "Globex Systems")

    def test_ambiguous_partial_name_lists_matches(self) -> None:
        with self.assertRaisesRegex(ValueError, "Acme Logistics, Acme Retail"):
            get_customer_bundle(self.db, "Acme")

    def test_like_wildcards_are_treated_literally(self) -> None:
        bundle = get_customer_bundle(self.db, "%")
        self.assertEqual(bundle["customer"]["name"], "Percent % Labs")


if __name__ == "__main__":
    unittest.main()