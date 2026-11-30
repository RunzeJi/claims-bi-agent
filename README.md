# Claims BI Agent

A command-line agent that answers insurance reporting questions with DuckDB results,
the SQL used to obtain them, and the reporting assumptions. The model runs through the OpenAI Responses API.

## Run from a clean checkout

Requirements are Python 3.12, an OpenAI API key with model access, and the supplied
`claims.duckdb`.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Place the supplied database at `./claims.duckdb` or set `CLAIMS_DB` in `.env` to
its absolute path. Supply `OPENAI_API_KEY` via the environment or the ignored
`.env` file. Then run:

```sh
python run_agent.py --question 'How many approved claims were there last month?' --as-of 2026-11-30
python run_sql.py --sql 'SELECT count(*) AS n FROM drug'
```

The default is the GPT-4.1 mini snapshot in `.env.example`. Set `OPENAI_MODEL`
to select a different Responses API model with function calling, and
`OPENAI_BASE_URL` if your environment uses a compatible endpoint.
Exported environment variables take precedence. The
reference date is required and controls reporting windows. Set `TRACE_FILE` to
capture tool calls and results as JSON Lines. The two commands write one JSON
object to stdout.

Both commands query the reporting schema. `claim` exposes current claim
versions and derived reporting fields. `claim_diagnosis` exposes claim and
diagnosis identifiers only. See [DESIGN.md](DESIGN.md) for the exact semantics.

## Interactive follow-ups

```sh
python run_chat.py --as-of 2026-11-30
```

Ask “How many approved visits were there last month?” and follow up with
“And in Malaysia?” The interaction uses recent questions and replies to resolve
references. Every new report runs a fresh query through the same guard. The
session uses one reference date and retains bounded excerpts from the last
six turns in memory. The interactive CLI calls the same Python tool loop
directly. Type `/sql` to view the most recent reply's SQL, `/reset` to clear the
conversation, or `/quit` to exit. Tool traces are written only when
`TRACE_FILE` is set. The two submission commands still run independently.

### Currency default and saved preference

Both entry points report amounts in SGD unless the question explicitly asks for
another output currency and the data supports it. This is the assignment's default
and applies in the standalone CLI, evaluation, and default interactive sessions.
Those modes do not read or write saved currency preferences.

To try the separate preference prototype, start the interactive CLI with
`--enable-currency-preferences`. Then type `/currency sgd` to save the preference,
`/currency` to see it, or `/currency default` to restore normal reporting
behavior. SGD-only amounts use the already converted net amount per claim.
The prototype hides unconverted claim amounts, exchange rates, and drug
costs in this mode. It does not provide SGD versions of gross and drug costs.

The preference belongs to the local OS account and is loaded on restart.
It is saved to `~/.config/claims-bi-agent/preferences.json`, or the path
passed with `--preferences-file`. A conversation reset leaves the preference
in place. Only the currency setting is stored in that file.

## Verification

```sh
python check_contract.py --db ./claims.duckdb
python -m unittest discover -s tests -v
python evaluate.py --db ./claims.duckdb --as-of 2026-11-30
```

The contract check and full evaluation make live API calls. The unit tests
create their own database and do not need API access. The evaluator runs the real
agent command, compares results with [hand-written DuckDB SQL](evaluation/expected.sql)
or an expected status, and replays the SQL the agent returned. It also parses the
user-facing answer and grades the visible numbers, labels, and non-answer explanations.
It prints per-question outcomes, writes `eval_summary.json` and
`evaluation/results.json`, and exits nonzero
if a case fails. An API availability, credential, or billing failure stops
the run with exit code 2 before a summary is written. Use `--only` for a
targeted rerun. See the [evaluation protocol](evaluation/PROTOCOL.md)
for the grading scope and proposed production acceptance criteria. The short
[evaluation summary](evaluation/PROTOCOL.md#evaluation-summary) includes representative responses.

The supplied dataset, environment file and local traces are
ignored by Git.
