"""Interactive claims reporting with bounded, in-memory conversation history."""

import argparse
import sys
from collections import deque
from datetime import date

from dotenv import load_dotenv

from contract import to_json
from run_agent import safe_answer_question

HISTORY_TURNS = 6


class Conversation:
    def __init__(self, as_of: str):
        self.as_of = as_of
        self.turns = deque(maxlen=HISTORY_TURNS)
        self.last_sql = []

    def ask(self, question: str) -> dict:
        history = [message for pair in self.turns for message in pair]
        reply = safe_answer_question(question, self.as_of, history=history)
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
    args = parser.parse_args()
    conversation = Conversation(args.as_of.isoformat())
    interactive = sys.stdin.isatty()
    if interactive:
        print(f"Claims BI reporting through {conversation.as_of}. /sql shows the last query. /reset starts over. /quit exits.")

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
        reply = conversation.ask(question)
        print(reply["answer"], flush=True)
        if reply["assumptions"]:
            print("\n".join(f"- {assumption}" for assumption in reply["assumptions"]), flush=True)


if __name__ == "__main__":
    main()
