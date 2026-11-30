import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from run_chat import HISTORY_TURNS, Conversation


class ConversationTest(unittest.TestCase):
    def test_saved_currency_survives_restart_and_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "user" / "preferences.json"
            command = [sys.executable, "run_chat.py", "--as-of", "2026-11-30",
                       "--preferences-file", str(profile)]

            def chat(*lines, enabled=True):
                args = command + (["--enable-currency-preferences"] if enabled else [])
                return subprocess.run(args, input="\n".join(lines) + "\n", check=True,
                                      text=True, capture_output=True, timeout=10).stdout

            default = "Currency: SGD by default, with other currencies on request."
            self.assertIn(default, chat("/currency", "/quit"))
            self.assertFalse(profile.exists())
            self.assertIn("Saved currency preference: SGD only.", chat("/currency sgd", "/quit"))
            self.assertEqual(json.loads(profile.read_text()), {"currency": "SGD"})
            self.assertEqual(chat("/currency", "/reset", "/currency").count("Currency: SGD only."), 2)
            disabled = chat("/currency", "/currency default", enabled=False)
            self.assertIn(default, disabled)
            self.assertIn("Saved currency preferences are disabled", disabled)
            self.assertEqual(json.loads(profile.read_text()), {"currency": "SGD"})
            chat("/currency default")
            self.assertIn(default, chat("/currency"))

    @patch("run_chat.safe_answer_question")
    def test_followup_receives_clarification_and_reset_clears_it(self, answer):
        answer.side_effect = [
            {"status": "clarify", "answer": "What period should I use?",
             "sql": [], "assumptions": []},
            {"status": "answered", "answer": "Approved claims: 7.",
             "sql": ["SELECT 7 AS approved_claims"], "assumptions": ["Used last month."]},
            {"status": "clarify", "answer": "What should I count?",
             "sql": [], "assumptions": []},
        ]
        session = Conversation("2026-11-30")
        session.ask("Count claims for a period I will specify.")
        session.ask("Last month.")
        self.assertEqual(answer.call_args.args, ("Last month.", "2026-11-30"))
        history = answer.call_args.kwargs["history"]
        self.assertEqual(history[0], {"role": "user", "content": "Count claims for a period I will specify."})
        self.assertEqual(json.loads(history[1]["content"])["answer_excerpt"], "What period should I use?")
        self.assertEqual(session.last_sql, ["SELECT 7 AS approved_claims"])

        session.reset()
        self.assertEqual(session.last_sql, [])
        session.ask("And in Malaysia?")
        self.assertEqual(answer.call_args.kwargs["history"], [])
        self.assertTrue(answer.call_args.kwargs["interactive"])

    @patch("run_chat.safe_answer_question")
    def test_memory_retains_only_recent_turns(self, answer):
        answer.return_value = {"status": "answered", "answer": "Drugs: 7.",
                               "sql": ["SELECT count(*) FROM drug"], "assumptions": []}
        session = Conversation("2026-11-30")
        for index in range(HISTORY_TURNS + 2):
            session.ask(f"Question {index}")
        history = answer.call_args.kwargs["history"]
        self.assertEqual(len(history), HISTORY_TURNS * 2)
        self.assertEqual(history[0]["content"], "Question 1")


if __name__ == "__main__":
    unittest.main()
