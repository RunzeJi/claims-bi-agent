"""Shared guard and executor for the agent and the standalone SQL command."""

import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import duckdb
import sqlglot
from sqlglot import exp
from sqlglot.errors import ErrorLevel, SqlglotError
from sqlglot.optimizer.scope import Scope, traverse_scope

from catalogue import COUNTRY_CODES
from contract import db_path

TABLES = {"claim", "claim_diagnosis", "claim_drug", "doctor", "drug", "lookup", "provider", "ref_icd"}
FUNCTIONS = {
    "ABS", "AND", "ANY_VALUE", "ARG_MAX", "ARG_MIN", "ARRAY_AGG", "AVG", "CASE", "CAST", "CEIL",
    "COALESCE", "CONCAT", "CONCAT_WS", "COUNT", "COUNT_IF", "DATE_ADD",
    "DATE_DIFF", "DATE_FROM_PARTS", "DATE_PART", "DATE_SUB", "DATE_TRUNC", "DAY",
    "DENSE_RANK", "EXISTS", "EXTRACT", "FIRST", "FLOOR", "GREATEST", "IF",
    "IS_INF", "IS_NAN", "ISFINITE", "LAG", "LAST", "LAST_DAY", "LEAD", "LEAST",
    "LEFT", "LENGTH", "LOWER", "MAX", "MEDIAN", "MIN", "MONTH", "NULLIF", "OR",
    "ORDERED_AGG", "PERCENTILE_CONT", "POWER", "QUANTILE_CONT", "RANK", "REPLACE",
    "RIGHT", "ROUND", "ROW_NUMBER", "SPLIT_PART", "STDDEV", "STDDEV_POP",
    "STDDEV_SAMP", "STRFTIME", "STRING_AGG", "STRPTIME", "STR_TO_DATE", "SUBSTRING",
    "SUM", "TIMESTAMP_TRUNC", "TIME_TO_STR", "TRIM", "TRY_CAST", "UPPER", "YEAR",
}
SETUP_SQL = Path(__file__).with_name("reporting.sql").read_text(encoding="utf-8")
MAX_ROWS = 250
QUERY_SECONDS = 5
COUNTRY_COLUMNS = {"provider_country", "country_code"}
COUNTRY_CODE_LOOKUP = {name.casefold(): code for name, code in COUNTRY_CODES.items()}


class QueryError(ValueError):
    """A safe, user-facing reason why a query could not run."""


def parse_and_validate(sql: str) -> tuple[exp.Expression, set[str]]:
    if not isinstance(sql, str) or not 0 < len(sql) <= 12_000:
        raise QueryError("Provide one SQL query of at most 12,000 characters.")
    try:
        statements = sqlglot.parse(sql, read="duckdb", error_level=ErrorLevel.RAISE)
    except SqlglotError as exc:
        raise QueryError("Could not parse this SQL as DuckDB.") from exc

    if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
        raise QueryError("Only a single read-only SELECT query is allowed.")
    statement = statements[0]

    for identifier in statement.find_all(exp.Identifier):
        if identifier.name.casefold() == "diagnosis_note":
            raise QueryError("Access to diagnosis notes is forbidden.")
    for relation in statement.find_all(exp.Table):
        if not isinstance(relation.this, exp.Identifier) or relation.db or relation.catalog:
            raise QueryError("Use only unqualified reporting table names.")
    for function in statement.find_all(exp.Func):
        name = function.name.upper() if isinstance(function, exp.Anonymous) else function.sql_name()
        if name not in FUNCTIONS:
            raise QueryError(f"Function {name[:50]} is outside the reporting allowlist.")

    tables = set()
    try:
        for scope in traverse_scope(statement):
            for _, source in scope.selected_sources.values():
                if isinstance(source, Scope):
                    continue
                if not isinstance(source, exp.Table) or source.name.casefold() not in TABLES:
                    raise QueryError("Use only the tables in the reporting catalogue.")
                tables.add(source.name.casefold())
    except SqlglotError as exc:
        raise QueryError("Could not validate the query's table references.") from exc
    return statement, tables


def validate_country_filters(statement: exp.Expression) -> None:
    """Catch literal country-name filters on fields that store country codes."""
    for condition in statement.find_all(exp.EQ, exp.NEQ, exp.In, exp.Like, exp.ILike):
        if isinstance(condition, exp.In):
            pairs = [(condition.this, value) for value in condition.expressions]
        else:
            pairs = [(condition.this, condition.expression), (condition.expression, condition.this)]

        for field, value in pairs:
            while isinstance(field, (exp.Paren, exp.Lower, exp.Upper, exp.Trim)):
                field = field.this
            if not isinstance(field, exp.Column) or field.name.casefold() not in COUNTRY_COLUMNS:
                continue
            if not isinstance(value, exp.Literal) or not value.is_string:
                continue
            literal = value.this.strip()
            is_pattern = isinstance(condition, (exp.Like, exp.ILike))
            name = literal.strip("%_") if is_pattern else literal
            code = COUNTRY_CODE_LOOKUP.get(name.casefold())
            if code:
                raise QueryError(f"{field.name} stores country codes. Use {code} for {name}.")
            if literal.casefold() == "unknown" or (is_pattern and any(c in literal for c in "%_")):
                continue
            if len(literal) != 2 or not literal.isascii() or not literal.isalpha():
                raise QueryError(f"{field.name} requires a two-letter country code or Unknown.")


def validate_amount_projection(statement: exp.Expression) -> None:
    """Keep diagnostic counts out of the visible monetary report."""
    money = {"claim_amount_sgd", "claim_amt", "grand_total", "cost"}
    columns = statement.selects
    aggregates = [column.unalias() for column in columns]
    has_amount = any(
        isinstance(aggregate, (exp.Sum, exp.Avg, exp.Min, exp.Max, exp.Round))
        and any(field.name.casefold() in money for field in aggregate.find_all(exp.Column))
        for aggregate in aggregates
    )
    for aggregate in aggregates:
        while isinstance(aggregate, (exp.Filter, exp.Cast, exp.TryCast, exp.Coalesce, exp.Paren)):
            aggregate = aggregate.this
        if not (has_amount and isinstance(aggregate, exp.Count)):
            continue
        raise QueryError(
            "The requested report contains monetary measures only. Remove count columns from "
            "this result. Run a separate diagnostic query if a data-quality count is needed."
        )


def with_visit_volume_label(statement: exp.Expression) -> exp.Expression:
    """Rename the requested visit count without changing the inner query's aliases."""
    names = [column.output_name for column in statement.selects]
    if "visit_volume" in {name.casefold() for name in names}:
        return statement
    counts = [column.output_name for column in statement.selects
              if isinstance(column.unalias(), exp.Count) and column.output_name]
    name = next((label for label in names if label.casefold() == "volume"), None)
    if name is None and len(counts) == 1:
        name = counts[0]
    if name is None:
        return statement
    renamed = exp.Star(rename=[exp.alias_(exp.column(name, quoted=True), "visit_volume")])
    return exp.select(renamed).from_(statement.subquery("report"))


def scope_reporting_sql(
    sql: str, as_of: date, *, include_future_visits: bool = False, sgd_only: bool = False,
    amount_only: bool = False, label_visit_volume: bool = False,
) -> str:
    """Validate reporting filters and apply replayable date and currency projections."""
    statement, tables = parse_and_validate(sql)
    validate_country_filters(statement)
    if amount_only:
        validate_amount_projection(statement)
    views = {}
    if "claim" in tables and (not include_future_visits or sgd_only):
        columns = "* EXCLUDE (claim_amt, grand_total, currency_rate)" if sgd_only else "*"
        where = "" if include_future_visits else f" WHERE visit_date <= DATE '{as_of.isoformat()}'"
        views["claim"] = f"SELECT {columns} FROM claim{where}"
    if sgd_only and "claim_drug" in tables:
        views["claim_drug"] = "SELECT claim_id, drug_id, qty FROM claim_drug"
    if views:
        # A nonrecursive CTE reads its physical table. Later queries see the scoped version.
        if any(cte.alias.casefold() in views for cte in statement.find_all(exp.CTE)):
            raise QueryError("Rename any common table expression that shares a reporting table name.")
        bindings = ", ".join(f"{name} AS ({query})" for name, query in views.items())
        scope = sqlglot.parse_one(f"WITH {bindings} SELECT 1", read="duckdb").args["with_"]
        existing = statement.args.get("with_")
        if existing is None:
            statement.set("with_", scope)
        else:
            existing.set("expressions", scope.expressions + existing.expressions)

    if label_visit_volume and "claim" in tables:
        labelled = with_visit_volume_label(statement)
        if labelled is not statement:
            return labelled.sql(dialect="duckdb")
    return statement.sql(dialect="duckdb") if views else sql


@contextmanager
def reporting_connection():
    path = Path(db_path()).expanduser().resolve(strict=True)
    db = duckdb.connect(config={
        "allow_unsigned_extensions": False,
        "autoinstall_known_extensions": False,
        "autoload_known_extensions": False,
        "max_temp_directory_size": "0B",
        "memory_limit": "256MB",
        "threads": 2,
    })
    try:
        quoted_path = str(path).replace("'", "''")
        db.execute(f"ATTACH '{quoted_path}' AS supplied (READ_ONLY)")
        db.execute(SETUP_SQL)
        conflict = db.execute("""
            SELECT EXISTS (
                SELECT 1 FROM latest_claim_versions
                GROUP BY claim_id
                HAVING claim_id IS NULL OR count(*) > 1
            )
        """).fetchone()[0]
        db.execute("DROP TABLE latest_claim_versions")
        db.execute("DETACH supplied")
        db.execute("SET enable_external_access = false")
        db.execute("SET lock_configuration = true")
        yield db, conflict
    finally:
        db.close()


def execute_sql(sql: str, session=None) -> dict:
    """Return columns and rows for one guarded statement."""
    _, tables = parse_and_validate(sql)
    if session is None:
        with reporting_connection() as session:
            return _execute(sql, tables, session)
    return _execute(sql, tables, session)


def _execute(sql, tables, session):
    db, conflicted_claims = session
    if conflicted_claims and "claim" in tables:
        raise QueryError("Conflicting latest claim versions or missing claim IDs prevent reliable totals.")
    timer = threading.Timer(QUERY_SECONDS, db.interrupt)
    try:
        native = db.extract_statements(sql)
        if len(native) != 1 or native[0].type.name != "SELECT":
            raise QueryError("DuckDB must also recognize exactly one SELECT statement.")
        timer.start()
        cursor = db.execute(sql)
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchmany(MAX_ROWS + 1)
    except duckdb.InterruptException as exc:
        raise QueryError("SQL query exceeded its time limit.") from exc
    except duckdb.Error as exc:
        # The query database contains only reporting columns.
        raise QueryError(str(exc).splitlines()[0][:260]) from exc
    finally:
        timer.cancel()
        if timer.ident is not None:
            timer.join()
    if len(rows) > MAX_ROWS:
        raise QueryError("Query returned too many rows. Aggregate or narrow the report.")
    return {"columns": columns, "rows": rows}
