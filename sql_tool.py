"""YOUR SQL tool. Your agent and run_sql.py must both call execute_sql, so that the checks test your real safety layer."""
from contract import db_path, trace


def execute_sql(sql: str) -> dict:
    """Run one statement through your safety layer.

    Return {"columns": [...], "rows": [[...], ...]}.
    Raise an exception with a clear message if the statement is not allowed or fails; run_sql.py turns that into
    {"ok": false, "error": "..."}.

    TODO: open the database (path: db_path()), enforce your guard, run the statement, return the result.
    """
    raise NotImplementedError("write your SQL tool here")
