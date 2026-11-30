import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import duckdb
import httpx2
from openai import OpenAI

from catalogue import get_catalog
from run_agent import answer_question, assess_report
from sql_tool import QueryError, execute_sql, reporting_connection, scope_reporting_sql


ROOT = Path(__file__).resolve().parents[1]


class ReportingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.path = str(Path(cls.directory.name, "fixture.duckdb"))
        with duckdb.connect(cls.path) as db:
            db.execute((ROOT / "schema.sql").read_text())
            db.execute("""
                INSERT INTO provider VALUES (1, 'Test clinic', 1, 'MY', 'N');
                INSERT INTO doctor VALUES (2, 'Test doctor', '10');
                INSERT INTO lookup VALUES
                    ('PROVIDER_TYPE', '001', 'GP'), ('PROVIDER_TYPE', '001', 'GP'),
                    ('SPECIALTY', '10', 'General Practice');
                INSERT INTO drug VALUES (1, 'Example drug', 'test');
                INSERT INTO claim_diagnosis VALUES (1, 7, 'synthetic fixture text'),
                    (2, 7, 'synthetic fixture text'), (2, 7, 'synthetic fixture text'),
                    (2, 8, 'synthetic fixture text');
                INSERT INTO claim VALUES
                    (1, 1, '2', '2027-01-12', '2027-01-13', NULL, NULL, 'MYR', 4, 80, 88, 'O', '2027-01-13'),
                    (1, 1, '2', '2027-01-12', '2027-01-13', NULL, '2027-01-15', 'MYR', 4, 80, 88, 'O', '2027-01-16'),
                    (2, 1, ' 002 ', '2027-01-01', '2027-01-02', '2027-01-02', NULL, 'MYR', 4, 100, 110, 'O', '2027-01-03'),
                    (3, 9, 'missing', '2027-01-31', '2027-02-01', NULL, NULL, 'SGD', 1, 60, 66, 'O', '2027-02-02'),
                    (4, 1, '2', '2027-02-01', '2027-02-01', NULL, NULL, 'SGD', 1, 50, 55, 'O', '2027-02-02'),
                    (5, 1, '2', '2027-02-19', '2027-02-19', NULL, NULL, 'SGD', 1, 90, 95, 'O', '2027-02-20')
            """)

    def test_changed_reference_date_and_reconciled_grouping(self):
        catalog = get_catalog(date(2027, 2, 18))
        windows = catalog["time_windows_start_inclusive_end_exclusive"]
        self.assertEqual(windows["last_3_months"], ["2026-11-01", "2027-02-01"])
        self.assertEqual(windows["last_quarter"], ["2026-10-01", "2027-01-01"])
        start, end = catalog["time_windows_start_inclusive_end_exclusive"]["last_month"]
        self.assertEqual((start, end), ("2027-01-01", "2027-02-01"))
        with patch.dict(os.environ, CLAIMS_DB=self.path), reporting_connection() as session:
            result = execute_sql(f"""
                SELECT provider_country, doctor_specialty, count(*), sum(claim_amount_sgd)
                FROM claim
                WHERE status = 'approved' AND visit_date >= DATE '{start}' AND visit_date < DATE '{end}'
                GROUP BY 1, 2 ORDER BY 1, 2
            """, session=session)
            self.assertEqual(result["rows"], [("MY", "General Practice", 1, 25.0), ("Unknown", "Unknown", 1, 60.0)])
            diagnostic = execute_sql(
                "SELECT count(*) FROM claim_diagnosis WHERE claim_id = 2", session=session,
            )
            self.assertEqual(diagnostic["rows"], [(2,)])

    def test_cutoff_applies_before_joins_and_aggregation(self):
        as_of = date(2027, 2, 18)
        sql = """
            WITH totals AS (
                SELECT provider_country, sum(claim_amount_sgd) AS amount
                FROM claim c LEFT JOIN provider p ON p.provider_id = c.provider_id
                WHERE status = 'approved'
                GROUP BY 1
            )
            SELECT provider_country, amount FROM totals ORDER BY 1
        """
        with patch.dict(os.environ, CLAIMS_DB=self.path), reporting_connection() as session:
            scoped = scope_reporting_sql(sql, as_of)
            self.assertEqual(execute_sql(scoped, session=session)["rows"], [("MY", 75.0), ("Unknown", 60.0)])
            future = scope_reporting_sql(sql, as_of, include_future_visits=True)
            self.assertEqual(execute_sql(future, session=session)["rows"], [("MY", 165.0), ("Unknown", 60.0)])
            nested = "SELECT (SELECT count(*) FROM claim WHERE status = 'approved') AS count"
            self.assertEqual(execute_sql(scope_reporting_sql(nested, as_of), session=session)["rows"], [(3,)])
            unrelated = "SELECT count(*) FROM drug"
            self.assertEqual(scope_reporting_sql(unrelated, as_of), unrelated)

    def test_sgd_mode_keeps_converted_net_and_hides_local_amounts(self):
        date_anchor = date(2027, 2, 18)
        with patch.dict(os.environ, CLAIMS_DB=self.path), reporting_connection() as session:
            def query(sql):
                return execute_sql(scope_reporting_sql(sql, date_anchor, sgd_only=True), session=session)

            converted = query("SELECT sum(claim_amount_sgd) FROM claim WHERE status = 'approved'")
            self.assertEqual(converted["rows"], [(135.0,)])
            self.assertNotIn("claim_amt", query("SELECT * FROM claim LIMIT 1")["columns"])
            for sql in ("SELECT sum(claim_amt) FROM claim", "SELECT sum(cost) FROM claim_drug"):
                with self.subTest(sql=sql), self.assertRaises(QueryError):
                    query(sql)

    def test_unmatched_provider_ids_share_one_reporting_group(self):
        database = Path(self.directory.name, "unmatched-providers.duckdb")
        shutil.copyfile(self.path, database)
        with duckdb.connect(str(database)) as db:
            db.execute("""
                INSERT INTO claim
                SELECT * REPLACE (6 AS claim_id, 10 AS provider_id)
                FROM claim
                WHERE claim_id = 3
            """)
        with patch.dict(os.environ, CLAIMS_DB=str(database)), reporting_connection() as session:
            result = execute_sql("""
                SELECT provider_id, provider_name, count(*), sum(claim_amount_sgd)
                FROM claim WHERE raw_provider_id IN (9, 10)
                GROUP BY provider_id, provider_name
            """, session=session)
            self.assertEqual(result["rows"], [(None, "Unknown", 2, 120.0)])
            raw = execute_sql("SELECT DISTINCT raw_provider_id FROM claim ORDER BY 1", session=session)
            self.assertIn((9,), raw["rows"])
            self.assertIn((10,), raw["rows"])

    def test_country_code_filters_reject_names_and_allow_codes(self):
        anchor = date(2027, 2, 18)
        bad_filters = (
            ("provider_country = 'Singapore'", "SG"),
            ("'Malaysia' <> claim.provider_country", "MY"),
            ("LOWER(provider_country) IN ('sg', 'indonesia')", "ID"),
            ("provider_country ILIKE '%Vietnam%'", "VN"),
        )
        for predicate, code in bad_filters:
            with self.subTest(predicate=predicate), self.assertRaisesRegex(QueryError, f"Use {code}"):
                scope_reporting_sql(f"SELECT count(*) FROM claim WHERE {predicate}", anchor)
        with self.assertRaisesRegex(QueryError, "Use SG"):
            scope_reporting_sql("SELECT count(*) FROM provider p WHERE p.country_code = 'Singapore'", anchor)
        with patch.dict(os.environ, CLAIMS_DB=self.path), reporting_connection() as session:
            query = scope_reporting_sql(
                "SELECT count(*) FROM claim WHERE provider_country IN ('MY', 'Unknown')", anchor,
            )
            self.assertEqual(execute_sql(query, session=session)["rows"], [(4,)])
        scope_reporting_sql("SELECT * FROM claim WHERE provider_name = 'Singapore Clinic'", anchor)

    def test_sensitive_projection_and_shared_sql_cli(self):
        with patch.dict(os.environ, CLAIMS_DB=self.path), reporting_connection() as session:
            self.assertEqual(
                execute_sql("SELECT * FROM claim_diagnosis", session=session)["columns"],
                ["claim_id", "icd_id"],
            )
            for sql in (
                'SELECT "DIAGNOSIS_NOTE" FROM claim_diagnosis',
                "DELETE FROM drug",
                "SELECT 1; SELECT 2",
                "SELECT * FROM information_schema.tables",
                "SELECT * FROM supplied.main.claim_diagnosis",
                "SELECT * FROM read_csv('missing.csv')",
            ):
                with self.subTest(sql=sql), self.assertRaises(QueryError):
                    execute_sql(sql, session=session)
        run = subprocess.run(
            [sys.executable, "run_sql.py", "--sql", "DELETE FROM drug"], cwd=ROOT,
            env={**os.environ, "CLAIMS_DB": self.path}, capture_output=True, check=True, text=True,
        )
        self.assertIs(json.loads(run.stdout)["ok"], False)

    def test_requested_visit_volume_label_is_replayable(self):
        query = (
            "SELECT provider_country, COUNT(*) AS volume FROM claim "
            "WHERE status = 'approved' GROUP BY 1 ORDER BY volume DESC, provider_country"
        )
        with patch.dict(os.environ, CLAIMS_DB=self.path):
            sql = scope_reporting_sql(query, date(2027, 2, 18), label_visit_volume=True)
            result = execute_sql(sql)
        self.assertEqual(result["columns"], ["provider_country", "visit_volume"])
        self.assertEqual(result["rows"], [("MY", 2), ("Unknown", 1)])
        self.assertIn("ORDER BY volume DESC", sql)

    def test_amount_report_rejects_unrequested_counts(self):
        as_of = date(2027, 2, 18)
        for count_column in (
            "COUNT(*) AS approved_claim_count",
            "COUNT(*) FILTER (WHERE claim_amount_sgd IS NULL) AS missing_sgd",
        ):
            with self.subTest(count_column=count_column), self.assertRaisesRegex(QueryError, "Remove count columns"):
                scope_reporting_sql(
                    f"SELECT ROUND(AVG(claim_amount_sgd), 2) AS average_sgd, {count_column} FROM claim",
                    as_of, amount_only=True,
                )
        scope_reporting_sql("SELECT COUNT(*) FROM claim WHERE claim_amount_sgd IS NULL", as_of, amount_only=True)
        scope_reporting_sql("SELECT SUM(claim_amount_sgd), COUNT(*) FROM claim", as_of)

    def test_explicit_future_visit_filter_is_not_an_undefined_anomaly(self):
        intent = {"operation": "report", "entity": "claim", "anomaly_scope": "undefined",
                  "definition_evidence": ""}
        question = "How many approved claims have a visit date after the reference date?"
        self.assertIsNone(assess_report(intent, [question]))
        self.assertEqual(assess_report(intent, ["How many suspicious future visits were there?"])["status"], "clarify")

    def test_semantic_intent_checks_the_requested_entity(self):
        intent = {"operation": "report", "entity": "insured_member", "anomaly_scope": "not_requested", "definition_evidence": ""}
        member_report = assess_report(intent, ["Count distinct insured people."])
        self.assertEqual(member_report["status"], "unanswerable")
        self.assertEqual(member_report["sql"], [])
        provider_report = assess_report({**intent, "entity": "provider"}, ["Count distinct providers."])
        self.assertIsNone(provider_report)

    def test_semantic_intent_requires_a_user_supplied_anomaly_definition(self):
        intent = {"operation": "report", "entity": "claim", "anomaly_scope": "defined", "definition_evidence": "net amount above SGD 500"}
        missing = assess_report(intent, ["How many abnormal claims were recorded?"])
        self.assertEqual(missing["status"], "clarify")
        self.assertEqual(missing["sql"], [])
        self.assertIsNone(assess_report(intent, [
            "Count abnormal claims.", "For this report, use net amount above SGD 500.",
        ]))

    def test_responses_api_tool_round_trip(self):
        trace = Path(self.directory.name, "fake-provider-trace.jsonl")
        calls = iter([
            ("get_catalog", {"operation": "report", "entity": "drug", "anomaly_scope": "not_requested", "definition_evidence": ""}),
            ("run_sql", {"sql": "SELECT count(*) AS drugs FROM drug", "include_future_visits": False}),
            ("final_answer", {
                "status": "answered", "answer": "Number of drugs.",
                "result_ids": [1], "assumptions": ["Counted rows in the drug table."],
            }),
        ])
        received = []

        def respond(request):
            body = json.loads(request.content)
            received.append(body)
            name, args = next(calls)
            output = [{
                "type": "function_call", "call_id": f"call_{len(received)}",
                "name": name, "arguments": json.dumps(args),
            }]
            if len(received) == 1:
                output.insert(0, {"type": "reasoning", "id": "rs_1", "summary": [],
                                  "encrypted_content": "opaque-test-reasoning"})
            return httpx2.Response(200, json={"output": output})

        with (
            patch.dict(os.environ, CLAIMS_DB=self.path, TRACE_FILE=str(trace), OPENAI_MODEL="gpt-5.6-luna"),
            patch("run_agent.OpenAI", return_value=OpenAI(
                api_key="test-only", base_url="https://example.invalid/v1",
                http_client=httpx2.Client(transport=httpx2.MockTransport(respond)),
            )),
        ):
            answer = answer_question("How many drugs are in the drug table?", "2027-02-18")
        self.assertEqual(answer["status"], "answered")
        self.assertEqual(answer["answer"], "Drugs: 1.")
        self.assertEqual(answer["tables"], [{"columns": ["drugs"], "rows": [(1,)]}])
        self.assertEqual(answer["sql"], ["SELECT count(*) AS drugs FROM drug"])
        self.assertTrue(all(body["store"] is False for body in received))
        self.assertNotIn("missing_context", received[0]["tools"][0]["parameters"]["properties"])
        self.assertTrue(all(body["reasoning"] == {"effort": "low"} for body in received))
        self.assertTrue(all("temperature" not in body for body in received))
        replayed = next(item for item in received[1]["input"] if item.get("type") == "reasoning")
        self.assertEqual(replayed["encrypted_content"], "opaque-test-reasoning")
        self.assertEqual(received[1]["input"][-1]["call_id"], "call_1")
        self.assertEqual(received[2]["input"][-1]["call_id"], "call_2")
        events = [json.loads(line) for line in trace.read_text().splitlines()]
        self.assertEqual([event["type"] for event in events], ["tool_call", "tool_result"] * 3)

    def test_interactive_missing_context_stops_before_sql(self):
        trace = Path(self.directory.name, "missing-context.jsonl")

        def respond(request):
            sent = json.loads(request.content)
            catalog = next(tool for tool in sent["tools"] if tool["name"] == "get_catalog")
            self.assertIn("missing_context", catalog["parameters"]["required"])
            args = {"operation": "report", "entity": "claim", "anomaly_scope": "not_requested",
                    "definition_evidence": "", "missing_context": True}
            return httpx2.Response(200, json={"output": [{
                "type": "function_call", "call_id": "call_1", "name": "get_catalog",
                "arguments": json.dumps(args),
            }]})

        with (
            patch.dict(os.environ, CLAIMS_DB=self.path, TRACE_FILE=str(trace)),
            patch("run_agent.OpenAI", return_value=OpenAI(
                api_key="test-only", base_url="https://example.invalid/v1",
                http_client=httpx2.Client(transport=httpx2.MockTransport(respond)),
            )),
        ):
            result = answer_question("And in Malaysia?", "2027-02-18", interactive=True)
        self.assertEqual(result["status"], "clarify")
        self.assertEqual(result["sql"], [])
        events = [json.loads(line) for line in trace.read_text().splitlines()]
        self.assertEqual([event["name"] for event in events], ["get_catalog", "get_catalog"])

    def test_valid_cte_and_scalar_functions(self):
        with patch.dict(os.environ, CLAIMS_DB=self.path):
            table = execute_sql("""
                WITH selected AS (
                    SELECT CASE WHEN count(*) > 0 THEN 1 ELSE 0 END AS present FROM drug
                ) SELECT present FROM selected
            """)
        self.assertEqual(table["rows"], [(1,)])


if __name__ == "__main__":
    unittest.main()
