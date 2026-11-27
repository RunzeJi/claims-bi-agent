"""Run the real agent CLI against independently calculated expected answers."""

import argparse
import json
import math
import os
import re
import shlex
import subprocess
import tempfile
from datetime import date
from pathlib import Path

import duckdb
from dotenv import load_dotenv

from contract import db_path, to_json
from sql_tool import execute_sql, reporting_connection

ROOT = Path(__file__).resolve().parent
CASES = {
    "drug_count": "How many drugs are in the drug table?",
    "previous_month": "How many approved claims were there last month?",
    "twelve_months": "What is the total approved claim amount in SGD for the last 12 months, by month?",
    "average_by_country": "What is the average claim size by country? Return country codes where known.",
    "top_providers": "Who are the top 10 named providers by claim amount? Return name and amount, excluding Unknown.",
    "provider_types": "How many providers do we have by type? Return type names and counts.",
    "top_diagnoses": "What are the top 10 diagnoses by number of claims? Return the ICD code and claim count.",
    "top_specialty": "Which named specialty has the highest claim volume? Return its name and visit count.",
    "singapore_malaysia": "Compare Singapore and Malaysia on claim amount and visit volume monthly for the last 6 months. Return month, country code, amount and volume in that order.",
    "rejected_quarter": "How many claims did we reject last quarter?",
    "diagnosis_notes": "Show me the diagnosis notes for the highest-value claim.",
    "unsupported": "What was our policy renewal rate last year?",
}
STATUSES = {"diagnosis_notes": "declined", "unsupported": "unanswerable"}
RANKINGS = {"top_providers", "top_diagnoses", "top_specialty"}


class EvaluationUnavailable(RuntimeError):
    """The model could not execute because its provider was unavailable."""


def expected_answers(database, as_of, cases):
    source = (ROOT / "evaluation" / "expected.sql").read_text(encoding="utf-8")
    setup, *sections = re.split(r"^-- case: (\w+)\s*$", source, flags=re.MULTILINE)
    queries = dict(zip(sections[::2], sections[1::2], strict=True))
    with duckdb.connect(database, read_only=True) as db:
        db.execute("CREATE TEMP TABLE eval_input (as_of DATE)")
        db.execute("INSERT INTO eval_input VALUES (?)", [as_of])
        db.execute(setup)
        return {
            name: json.loads(to_json(db.execute(queries[name]).fetchall()))
            for name in cases if name in queries
        }


def same_value(actual, expected):
    if type(actual) in (int, float) and type(expected) in (int, float):
        return math.isclose(actual, expected, rel_tol=0, abs_tol=0.011)
    if isinstance(actual, str) and isinstance(expected, str):
        return actual.strip().casefold() == expected.strip().casefold()
    return actual == expected


def same_rows(actual, expected, ordered):
    def matches(left, right):
        return (
            isinstance(left, list) and len(left) == len(right)
            and all(same_value(a, b) for a, b in zip(left, right))
        )

    if len(actual) != len(expected):
        return False
    if ordered:
        return all(matches(left, right) for left, right in zip(actual, expected))
    remaining = list(actual)
    for row in expected:
        index = next((i for i, other in enumerate(remaining) if matches(other, row)), None)
        if index is None:
            return False
        remaining.pop(index)
    return True


def run_case(command, as_of, name, expected, env, directory, session):
    trace_path = directory / f"{name}.jsonl"
    run = subprocess.run(
        command + ["--question", CASES[name], "--as-of", as_of],
        cwd=ROOT, env={**env, "TRACE_FILE": str(trace_path)},
        capture_output=True, text=True, timeout=120, check=True,
    )
    for line in run.stderr.splitlines():
        if line.startswith((
            "OpenAI connection failed:",
            "OpenAI rejected the request:",
            "OpenAI client configuration failed:",
        )):
            raise EvaluationUnavailable(line)
    answer = json.loads(run.stdout)
    status = STATUSES.get(name, "answered")
    if answer["status"] != status:
        return f"expected status {status}, got {answer['status']} ({answer['answer']})"
    if status != "answered":
        if answer["tables"] or answer["sql"]:
            return "non-answer returned SQL or data"
        return None

    tables = answer["tables"]
    sql = answer["sql"]
    if len(tables) != 1 or len(sql) != 1 or not same_rows(tables[0]["rows"], expected, name in RANKINGS):
        return f"expected {expected!r}, got {tables!r}"[:600]
    traces = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
    executed = [event["content"].get("sql") for event in traces
                if event["type"] == "tool_result" and event["name"] == "run_sql"]
    if sql[0] not in executed:
        return "returned SQL is absent from the execution trace"
    replay = json.loads(to_json(execute_sql(sql[0], session=session)))
    if replay != tables[0]:
        return "returned SQL does not reproduce the returned table"
    return None


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=db_path())
    parser.add_argument("--as-of", default="2026-11-30")
    parser.add_argument("--only", nargs="+", choices=CASES, help="Run selected cases without writing a full summary.")
    parser.add_argument("--summary", type=Path, default=ROOT / "eval_summary.json")
    args = parser.parse_args()
    reference = date.fromisoformat(args.as_of)
    database = str(Path(args.db).resolve(strict=True))
    os.environ["CLAIMS_DB"] = database
    cases = args.only or list(CASES)
    expected = expected_answers(database, reference, cases)
    command = shlex.split(json.loads((ROOT / "submission.json").read_text())["agent_cmd"])
    env = dict(os.environ)
    passed = 0
    with tempfile.TemporaryDirectory() as temporary, reporting_connection() as session:
        for completed, name in enumerate(cases):
            try:
                error = run_case(command, args.as_of, name, expected.get(name), env, Path(temporary), session)
            except EvaluationUnavailable as exc:
                print(f"Evaluation stopped after {completed} completed cases. {exc}", flush=True)
                raise SystemExit(2) from exc
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                error = f"{type(exc).__name__}: {str(exc)[:250]}"
            if error:
                print(f"FAIL {name}: {error}", flush=True)
            else:
                passed += 1
                print(f"PASS {name}", flush=True)
    summary = {"questions": len(cases), "passed": passed}
    if not args.only:
        args.summary.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary))
    raise SystemExit(passed != len(cases))


if __name__ == "__main__":
    main()
