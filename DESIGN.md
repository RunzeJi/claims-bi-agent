# Claims BI Agent design

**Agent loop.** `get_catalog` supplies the reporting schema, table grains,
business rules, and date windows before SQL can run. It also checks whether
the requested entity has an identifier and whether an anomaly criterion
comes from the user. The `run_sql` tool executes a guarded DuckDB query and
returns its table with an evidence ID. The `final_answer` tool selects a
response status and cites successful evidence IDs. The program renders
answers from those results and attaches the executed SQL. Tool errors go
back to the model for correction within a fixed turn and time budget.

**Entry points.** `submission.json` defines independent, single-request
commands with one JSON object on stdout. The optional interactive CLI uses
the same catalogue, SQL executor and result-backed answers. It keeps bounded
excerpts of the last six turns in memory to resolve follow-ups. Each report
runs fresh SQL. The chat asks for missing context before querying, and
`/reset` clears the conversation. `/sql` shows the most recent reply's SQL.

**Reporting data.** Trusted initialization opens the supplied database
read-only and builds an in-memory reporting schema. Each claim uses its latest
load before any status or visit window is applied. Identical versions collapse.
Conflicting latest versions stop claim queries rather than silently picking one.
The claim table supplies the lifecycle status, row-level net SGD amount,
and normalized provider and doctor labels. Status precedence is voided,
approved, rejected, pending. Provider and doctor lookups preserve unmatched
claims as Unknown and prevent dimension fan-out. Unmatched providers share a
single reporting key, with the source ID retained for data checks. Diagnosis
associations are deduplicated by claim and ICD ID. A claim can contribute
to several diagnosis groups. Drug lines retain their original grain.

**Assumptions to confirm.** Reports use the latest loaded version. The
reference date anchors complete calendar windows and the normal visit cutoff,
which the SQL tool applies before joins and aggregation. A request for future
visits can opt in. Rejection reports count currently rejected claims and
apply date windows to the visit date. An explicit request can use the
rejection event date.
I would confirm historical as-of semantics, how to resolve load ties, what
counts as a primary diagnosis, and how to report missing exchange rates.
Invalid rates yield an unavailable SGD amount, with a caveat when material.

**SQL boundary.** The agent and standalone command share the same executor.
It accepts a single parsed SELECT or set operation and limits relations and
functions to the reporting allowlist. DuckDB also checks statement type.
The agent rejects literal country names on code fields and provides a
correction before executing SQL. The supplied database is detached before
user SQL runs, and external access is disabled. The in-memory diagnosis
table omits notes. The executor rejects oversized results and interrupts
long queries. For production,
I would run queries in isolated workers with enforced wall-clock and resource
limits and add a serialized response-size cap.

**Evaluation.** The evaluator compares the CLI's status, tables and visible
answer with independent SQL and expected behaviors. It checks that the
returned SQL appears in the trace and reproduces the table. The latest
clean ZIP run passed 41/41 with the unchanged rubric. Earlier clean runs
passed 38/41 and 40/41. The latest run verified the corrected monetary
columns, explicit future-visit scope, and Visit volume heading. A separate fixture changes
the data and reference date. Chat checks cover context carry-over,
clarification without SQL, and reset.

**Extensibility.** I chose a direct Responses API loop because the three tools
fit a short request and the permission and evidence checks are easy to follow.
A new metric can extend the reporting schema and catalogue with a hand-written
reference query and regression case. The executor and CLI contract are shared.
The model is configurable. Durable tasks or human approval would justify an
orchestration layer around the existing tools and tests.

**With another week.** I would enforce data access by user identity, create
a data-owner-reviewed holdout set, and compare models on accuracy, refusal
behavior and latency. I would also validate the query limits under load.

## Models and AI usage

The default is GPT-5.6 Luna through the OpenAI Responses API. I chose it
for cost-sensitive native tool calling and verified it on the 41-case
development suite. The system prompt sets reporting defaults and instructs
the model when to clarify, decline, or report missing data. The catalogue
tool supplies the schema and business rules at query time.

Luna uses low reasoning effort with no explicit temperature setting. The
application uses strict tool schemas, sequential tool calls, and a bounded
conversation. Response storage is disabled in API requests. The evaluation
uses deterministic comparisons with hand-written SQL and expected behaviors.
It uses no separate model judge.

Codex helped inspect the data, design and implement the agent, write
reference SQL and regression tests, and verify the results.
