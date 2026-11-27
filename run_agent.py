"""Contract command 1:  python run_agent.py --question "..." --as-of 2026-11-30   (prints one JSON object)"""
import argparse, traceback

from contract import log, to_json, trace


def answer_question(question: str, as_of: str) -> dict:
    """YOUR AGENT. Return a dict with the keys status, answer, tables, sql, assumptions.

    status:       "answered" | "clarify" | "declined" | "unanswerable"
    tables:       [{"columns": [...], "rows": [[...], ...]}]  every figure you report goes here, even a single number
    as_of:        treat this as today; never read the system clock
    Run every query through sql_tool.execute_sql, and call trace() for each tool call and tool result.
    """
    # TODO: replace this placeholder with your tool-calling loop.
    return {"status": "unanswerable", "answer": "Not implemented yet.", "tables": [], "sql": [], "assumptions": []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--question", required=True)
    ap.add_argument("--as-of", required=True)
    a = ap.parse_args()
    try:
        result = answer_question(a.question, a.as_of)
    except Exception as e:                      # always emit valid JSON, but keep the traceback for you
        log(traceback.format_exc())
        result = {"status": "unanswerable", "answer": f"Internal error: {e}", "tables": [], "sql": [], "assumptions": []}
    print(to_json(result))


if __name__ == "__main__":
    main()
