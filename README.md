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

The default is GPT-5.6 Luna with low reasoning effort. Set `OPENAI_MODEL`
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
directly. If a follow-up depends on a report that is absent, the agent asks
for the missing context before querying. Type `/sql` to view the most recent
reply's SQL, `/reset` to clear the conversation, or `/quit` to exit. Tool traces are written only when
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
```

The contract check calls the model. The unit tests create their own database
and run without API access.

### Reproduce the evaluation

The latest clean ZIP run passed **40/41 development cases** on the supplied
synthetic database. All SQL/data checks passed, with one visible column-label failure. Cases cover numerical reports, missing data, clarification, and
refusal. For example, the last-month count matched the reference at 1,775
approved claims. The agent asked for a definition of unusual claims before
querying. See the [short evaluation summary](evaluation/PROTOCOL.md#evaluation-summary).

1. Complete the setup above. Place the supplied database at `./claims.duckdb`
   and supply `OPENAI_API_KEY`. Use the default `OPENAI_MODEL` from
   `.env.example` to match the recorded run.
2. From the project root, run the evaluation. Pass a different database path
   with `--db` if needed.

   ```sh
   python evaluate.py --db ./claims.duckdb --as-of 2026-11-30
   ```

3. Check the terminal for each question's result. The run writes
   [`eval_summary.json`](eval_summary.json) and
   [`evaluation/results.json`](evaluation/results.json). A failed case
   makes the command exit nonzero. An API availability, credential, or
   billing failure stops the run with exit code 2 before writing a new summary.

The runner sends live requests through the actual Agent command. It compares
returned data and user-visible answers with [independent DuckDB SQL](evaluation/expected.sql)
and expected behaviors, then replays the returned SQL. Use `--only` plus one or
more case names for a targeted rerun. See the [evaluation protocol](evaluation/PROTOCOL.md)
for the grading scope and proposed production acceptance criteria.

The supplied dataset, environment file and local traces are
ignored by Git.
