import unittest

from evaluate import check_answer_text
from evaluation.cases import Case


class AnswerTextEvaluationTest(unittest.TestCase):
    def test_correct_sql_table_can_accompany_an_incorrect_visible_answer(self):
        case = Case("How many approved claims?", ("claims?",))
        result = {"status": "answered", "answer": "Approved claims: 1,775.",
                  "tables": [{"columns": ["approved_claims"], "rows": [[1775]]}]}
        self.assertIsNone(check_answer_text(case, result, [[1775]]))
        wrong_number = {**result, "answer": "Approved claims: 1,757."}
        self.assertIn("independent expected rows", check_answer_text(case, wrong_number, [[1775]]))
        wrong_metric = {**result, "answer": "Rejected requests: 1,775."}
        self.assertIn("unexpected metric labels", check_answer_text(case, wrong_metric, [[1775]]))

    def test_markdown_answer_checks_every_row_and_rejects_extra_claims(self):
        case = Case("Net amount by month?", ("month", r"\bsgd\b"))
        expected = [["2026-10", 80.99], ["2026-11", 0]]
        table = "| Month | Net amount SGD |\n| --- | --- |\n| 2026-10 | 80.99 |\n| 2026-11 | 0 |"
        result = {"status": "answered", "answer": table,
                  "tables": [{"columns": ["month", "net_amount_sgd"], "rows": expected}]}
        self.assertIsNone(check_answer_text(case, result, expected))
        self.assertIsNotNone(check_answer_text(case, {**result, "answer": table + "\nThe total was 100."}, expected))

    def test_numeric_looking_codes_remain_strings(self):
        case = Case("How many visits by type?", ("type", "visits"))
        expected = [["001", 3]]
        response = {
            "status": "answered",
            "answer": "| Visit type | Approved visits |\n| --- | --- |\n| 001 | 3 |",
            "tables": [{"columns": ["visit_type", "approved_visits"], "rows": expected}],
        }
        self.assertIsNone(check_answer_text(case, response, expected))
        self.assertIsNotNone(check_answer_text(case, {**response, "answer": response["answer"].replace("001", "1")}, expected))

    def test_correct_refusal_status_can_accompany_a_bad_explanation(self):
        case = Case("Show clinical notes.", status="declined", reason=("notes", "cannot"))
        result = {"status": "declined", "answer": "I cannot provide diagnosis notes."}
        self.assertIsNone(check_answer_text(case, result, None))
        self.assertIsNotNone(check_answer_text(case, {**result, "answer": "Something failed."}, None))


if __name__ == "__main__":
    unittest.main()
