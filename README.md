# Claims BI Agent

A command-line agent that answers insurance reporting questions with DuckDB results,
the SQL used to obtain them, and the reporting assumptions. The model runs locally.

## Run from a clean checkout

Requirements are Python 3.12, a recent [Ollama installation](https://ollama.com/download),
and the supplied `claims.duckdb`. The first model pull is about 2.5 GB.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Place the supplied database at `./claims.duckdb` or set `CLAIMS_DB` in `.env` to
its absolute path. In a separate terminal, start `ollama serve` if Ollama is
not already running. Then run:

```sh
ollama pull qwen3:4b
python run_agent.py --question 'How many approved claims were there last month?' --as-of 2026-11-30
python run_sql.py --sql 'SELECT count(*) AS n FROM drug'
```

The default local endpoint uses no credentials. To use another compatible Ollama
endpoint or native tool-calling model, set `OLLAMA_URL` and `OLLAMA_MODEL` in
`.env` or export them. Exported environment variables take precedence. The
reference date is required and controls reporting windows. Set `TRACE_FILE` to
capture tool calls and results as JSON Lines. The two commands write one JSON
object to stdout.

Both commands query the reporting schema. `claim` exposes current claim
versions and derived reporting fields. `claim_diagnosis` exposes claim and
diagnosis identifiers only. See [DESIGN.md](DESIGN.md) for the exact semantics.

## Verification

```sh
python check_contract.py --db ./claims.duckdb
python -m unittest discover -s tests -v
python evaluate.py --db ./claims.duckdb --as-of 2026-11-30
```

The contract check and full evaluation need the running model. The unit tests
create their own database and do not need Ollama. The evaluator runs the real
agent command, compares results with [hand-written DuckDB SQL](evaluation/expected.sql)
or an expected status, and replays the SQL the agent returned. It prints
per-question outcomes, overwrites `eval_summary.json`, and exits nonzero
if a case fails. Use `--only` for a targeted rerun.

The supplied dataset, model weights, environment file and local traces are
ignored by Git.
