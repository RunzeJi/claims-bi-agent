"""Interactive claims reporting with bounded, in-memory conversation history."""

import argparse
import sys
from collections import deque
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from contract import to_json
from preferences import DEFAULT_PATH, load_currency, save_currency
from run_agent import safe_answer_question

HISTORY_TURNS = 6
DEFAULT_CURRENCY = "SGD by default, with other currencies on request."


class Conversation:
    def __init__(self, as_of: str, *, sgd_only: bool = False):
        self.as_of = as_of
        self.sgd_only = sgd_only
        self.turns = deque(maxlen=HISTORY_TURNS)
        self.last_sql = []

    def ask(self, question: str) -> dict:
        history = [message for pair in self.turns for message in pair]
        reply = safe_answer_question(
            question, self.as_of, history=history, sgd_only=self.sgd_only, interactive=True,
        )
        self.last_sql = reply["sql"]
        context = to_json({
            "status": reply["status"],
            "answer_excerpt": reply["answer"][:1_600],
            "assumptions_excerpt": "\n".join(reply["assumptions"])[:600],
            "sql_excerpt": "\n".join(reply["sql"])[:1_400],
        })
        self.turns.append((
            {"role": "user", "content": question[:1_600]},
            {"role": "assistant", "content": context},
        ))
        return reply

    def reset(self):
        self.turns.clear()
        self.last_sql = []


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument("--enable-currency-preferences", action="store_true",
                        help="Opt in to loading and saving the local currency preference.")
    parser.add_argument("--preferences-file", type=Path, default=DEFAULT_PATH)
    args = parser.parse_args()
    path = args.preferences_file.expanduser() if args.enable_currency_preferences else None
    try:
        sgd_only = load_currency(path) if path is not None else False
    except (OSError, ValueError) as exc:
        parser.error(f"Could not load preferences: {exc}")
    conversation = Conversation(args.as_of.isoformat(), sgd_only=sgd_only)
    interactive = sys.stdin.isatty()
    if interactive:
        print(f"Claims BI reporting through {conversation.as_of}. /currency shows the reporting currency. /sql shows the last query. /reset starts over. /quit exits.")

    while True:
        try:
            question = input("\nYou> " if interactive else "").strip()
        except (EOFError, KeyboardInterrupt):
            if interactive:
                print()
            return
        if not question:
            continue
        command = question.casefold()
        if command == "/quit":
            return
        if command == "/reset":
            conversation.reset()
            print("Conversation cleared.")
            continue
        if command == "/sql":
            print("\n\n".join(conversation.last_sql) or "There is no SQL for the last reply.")
            continue
        if command == "/currency":
            print("Currency: SGD only." if conversation.sgd_only else f"Currency: {DEFAULT_CURRENCY}")
            continue
        if command.startswith("/currency ") and path is None:
            print("Saved currency preferences are disabled for this session.")
            continue
        if command in ("/currency sgd", "/currency default"):
            sgd_only = command.endswith("sgd")
            try:
                save_currency(path, sgd_only)
            except OSError as exc:
                print(f"Could not save currency preference: {exc}", file=sys.stderr)
                continue
            conversation.sgd_only = sgd_only
            print("Saved currency preference: SGD only." if sgd_only else f"Saved currency preference: {DEFAULT_CURRENCY}")
            continue
        if command.startswith("/currency "):
            print("Use /currency, /currency sgd, or /currency default.")
            continue
        reply = conversation.ask(question)
        print(reply["answer"], flush=True)
        if reply["assumptions"]:
            print("\n".join(f"- {assumption}" for assumption in reply["assumptions"]), flush=True)


if __name__ == "__main__":
    main()
