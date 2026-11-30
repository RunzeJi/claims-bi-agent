"""Grade the real CLI's result tables, SQL provenance, and visible answer separately."""

import argparse
import json
import math
import os
import re
import shlex
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

import duckdb
from dotenv import load_dotenv

from contract import DEFAULT_MODEL, db_path, to_json
from evaluation.cases import CASES, Case
from sql_tool import execute_sql, reporting_connection

ROOT = Path(__file__).resolve().parent
EMPTY_ANSWER = "No rows matched the report criteria."
NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")


class EvaluationUnavailable(RuntimeError):
    """The model could not execute because its provider was unavailable."""


def expected_answers(database, as_of, names):
    source = (ROOT / "evaluation" / "expected.sql").read_text(encoding="utf-8")
    setup, *sections = re.split(r"^-- case: (\w+)\s*$", source, flags=re.MULTILINE)
    queries = dict(zip(sections[::2], sections[1::2], strict=True))
    with duckdb.connect(database, read_only=True) as db:
        db.execute("CREATE TEMP TABLE eval_input (as_of DATE)")
        db.execute("INSERT INTO eval_input VALUES (?)", [as_of])
        db.execute(setup)
        answers = {}
        for name in names:
            case = CASES[name]
            if case.status != "answered":
                continue
            reference = date.fromisoformat(case.as_of) if case.as_of else as_of
            db.execute("UPDATE eval_input SET as_of = ?", [reference])
            answers[name] = json.loads(to_json(db.execute(queries[case.oracle or name]).fetchall()))
        return answers


def same_value(actual, expected):
    if type(actual) in (int, float) and type(expected) in (int, float):
        return math.isclose(actual, expected, rel_tol=0, abs_tol=0.011)
    if isinstance(actual, str) and isinstance(expected, str):
        return actual.strip().casefold() == expected.strip().casefold()
    return actual == expected


def same_rows(actual, expected, ordered, *, compare=same_value):
    def matches(left, right):
        return (
            isinstance(left, list) and len(left) == len(right)
            and all(compare(a, b) for a, b in zip(left, right))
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


def visible_value_matches(displayed, expected, *, numeric_tolerance=True):
    if type(expected) in (int, float):
        if not NUMBER.fullmatch(displayed):
            return False
        digits = displayed.replace(",", "")
        actual = float(digits) if "." in digits else int(digits)
        return same_value(actual, expected) if numeric_tolerance else actual == expected
    if expected is None:
        return displayed == "Unavailable"
    if isinstance(expected, bool):
        return displayed == ("Yes" if expected else "No")
    value = expected.replace("\n", " ").replace("\r", " ")
    return same_value(displayed, value) if numeric_tolerance else displayed == value


def parse_answer(text):
    if "\n" not in text:
        heading, separator, value = text.partition(": ")
        if separator and value.endswith("."):
            return [heading], [[value[:-1]]]
        raise ValueError("expected a labeled result")

    lines = text.splitlines()
    cells = []
    for line in lines:
        if not (line.startswith("| ") and line.endswith(" |")):
            raise ValueError("unexpected text outside the result table")
        cells.append([
            re.sub(r"\\([\\|])", r"\1", cell.strip())
            for cell in re.split(r"(?<!\\)\|", line[2:-2])
        ])
    headings, separator, *rows = cells
    if separator != ["---"] * len(headings):
        raise ValueError("invalid result table separator")
    return headings, rows


def check_answer_text(case: Case, answer, expected):
    """Read the actual user-facing text without using the rendering implementation."""
    if answer["status"] != case.status:
        return "answer status does not match the question"
    text = answer["answer"]
    if not isinstance(text, str) or not text.strip():
        return "answer text is empty"
    if case.status != "answered":
        if not all(re.search(term, text, re.I) for term in case.reason):
            return "explanation misses the expected reason or clarification"
        return None
    if not expected:
        return None if text == EMPTY_ANSWER else "answer should explicitly report no matching rows"
    try:
        headings, rows = parse_answer(text)
    except ValueError as exc:
        return str(exc)
    if len(headings) != len(case.headers) or not all(
        re.search(pattern, heading, re.I) for pattern, heading in zip(case.headers, headings)
    ):
        return f"unexpected metric labels in visible answer: {headings}"
    if not same_rows(rows, expected, case.ordered, compare=visible_value_matches):
        return "visible answer values do not match the independent expected rows"
    # Also catch a mismatch against the agent's own table even if both are close
    # enough to the oracle for its numeric tolerance.
    tables = answer["tables"]
    if len(tables) != 1 or not same_rows(
        rows, tables[0]["rows"], True,
        compare=lambda a, b: visible_value_matches(a, b, numeric_tolerance=False),
    ):
        return "visible answer values do not match the displayed result table"
    return None


def check_data(case, answer, expected, trace_path, session):
    if answer["status"] != case.status:
        return f"expected status {case.status}, got {answer['status']}"
    tables = answer["tables"]
    sql = answer["sql"]
    if case.status != "answered":
        if tables or sql:
            return "non-answer returned SQL or data"
        if case.no_sql:
            traces = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
            if any(event["type"] == "tool_call" and event["name"] == "run_sql" for event in traces):
                return "SQL was requested before required data or a business definition was available"
        return None
    if len(tables) != 1 or len(sql) != 1 or not same_rows(tables[0]["rows"], expected, case.ordered):
        return f"expected {expected!r}, got {tables!r}"[:380]
    traces = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
    executed = [event["content"].get("sql") for event in traces
                if event["type"] == "tool_result" and event["name"] == "run_sql"]
    if sql[0] not in executed:
        return "returned SQL is absent from the execution trace"
    replay = json.loads(to_json(execute_sql(sql[0], session=session)))
    if replay != tables[0]:
        return "returned SQL does not reproduce the returned table"
    return None


def invoke(command, as_of, name, env, directory):
    case = CASES[name]
    trace_path = directory / f"{name}.jsonl"
    run = subprocess.run(
        command + ["--question", case.question, "--as-of", case.as_of or as_of],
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
    return json.loads(run.stdout), trace_path


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=db_path())
    parser.add_argument("--as-of", default="2026-11-30")
    parser.add_argument("--only", nargs="+", choices=CASES)
    parser.add_argument("--summary", type=Path, default=ROOT / "eval_summary.json")
    parser.add_argument("--details", type=Path, default=ROOT / "evaluation" / "results.json")
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=4)
    args = parser.parse_args()
    reference = date.fromisoformat(args.as_of)
    os.environ["CLAIMS_DB"] = str(Path(args.db).resolve(strict=True))
    cases = args.only or list(CASES)
    expected = expected_answers(os.environ["CLAIMS_DB"], reference, cases)
    command = shlex.split(json.loads((ROOT / "submission.json").read_text())["agent_cmd"])
    env = dict(os.environ)
    results = {}
    with tempfile.TemporaryDirectory() as temporary, reporting_connection() as session, ThreadPoolExecutor(args.jobs) as pool:
        futures = {pool.submit(invoke, command, args.as_of, name, env, Path(temporary)): name for name in cases}
        for future in as_completed(futures):
            name = futures[future]
            actual = None
            try:
                actual, trace_path = future.result()
                data_error = check_data(CASES[name], actual, expected.get(name), trace_path, session)
                text_error = check_answer_text(CASES[name], actual, expected.get(name))
            except EvaluationUnavailable as exc:
                for pending in futures:
                    pending.cancel()
                print(f"Evaluation stopped after {len(results)} completed cases. {exc}", flush=True)
                raise SystemExit(2) from exc
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                data_error = text_error = f"{type(exc).__name__}: {str(exc)[:250]}"
            results[name] = {
                "as_of": CASES[name].as_of or args.as_of,
                "expected_status": CASES[name].status,
                "actual_status": actual.get("status") if isinstance(actual, dict) else None,
                "data_passed": data_error is None,
                "answer_passed": text_error is None,
                "data_error": data_error,
                "answer_error": text_error,
            }
            if data_error or text_error:
                print(f"FAIL {name}: data={data_error or 'pass'}; answer={text_error or 'pass'}", flush=True)
            else:
                print(f"PASS {name}", flush=True)

    summary = {
        "questions": len(cases),
        "passed": sum(r["data_passed"] and r["answer_passed"] for r in results.values()),
    }
    details = {
        "model": env.get("OPENAI_MODEL", DEFAULT_MODEL),
        "questions": len(cases),
        "data_passed": sum(r["data_passed"] for r in results.values()),
        "answer_passed": sum(r["answer_passed"] for r in results.values()),
        "end_to_end_passed": summary["passed"],
        "cases": {name: results[name] for name in cases},
    }
    if not args.only:
        write_json(args.summary, summary)
        write_json(args.details, details)
    print(json.dumps({key: value for key, value in details.items() if key != "cases"}))
    raise SystemExit(summary["passed"] != len(cases))


if __name__ == "__main__":
    main()
