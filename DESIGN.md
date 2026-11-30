# Claims BI Agent design

**Agent loop.** `get_catalog` supplies the reporting schema, table grains,
business rules, and date windows before SQL can run. It also checks whether
the requested entity has an identifier and whether an anomaly criterion
comes from the user. The `run_sql` tool executes a guarded DuckDB query and
returns its table with an evidence ID. The `final_answer` tool selects a
response status and cites successful evidence IDs. The program renders
answers from those results and attaches the executed SQL. Tool errors go
back to the model for correction within a fixed turn and time budget.

**Reporting data.** Trusted initialization opens the supplied database
read-only and builds an in-memory reporting schema. Each claim uses its latest
load before any status or visit window is applied. Identical versions collapse.
Conflicting latest versions stop claim queries rather than silently picking one.
The claim table supplies the lifecycle status, row-level net SGD amount,
and normalized provider and doctor labels. Status precedence is voided,
approved, rejected, pending. Provider and doctor lookups preserve unmatched
claims as Unknown and prevent dimension fan-out. Unmatched providers share a
single reporting key, with the source ID retained for data checks. Diagnosis
associations are deduplicated by claim and ICD ID. One claim can contribute to several diagnosis
groups. Drug lines retain their original grain.

**Assumptions to confirm.** I would ask whether the reference date is meant
to reconstruct what staff knew on that date, and whether a rejection report
tracks rejection events or currently rejected claims. I used the latest loaded
version available in the file, and treat the reference date as the visit cutoff
and calendar anchor. The SQL tool compiles the visit cutoff into the claim
relation before joins and aggregation, even for questions without a time
window. The returned SQL includes the cutoff for replay. Requests about
future-dated visits can explicitly opt in. The default rejection report
counts currently rejected claims by visit date. Event-date reporting requires an explicit request. I
would also confirm how to resolve ties in load timestamps, how to attribute a
primary diagnosis, and how to report amounts when exchange rates are missing.
A nonpositive or nonfinite rate yields an unavailable SGD amount and the
catalogue instructs the agent to surface that gap when it affects an answer.

**SQL boundary.** The agent and standalone command share the same executor.
It accepts a single parsed SELECT or set operation and limits relations and
functions to the reporting allowlist. DuckDB also checks statement type.
The agent rejects literal country names on code fields and provides a
correction before executing SQL. The
supplied catalog is detached before executing user SQL and external access is
then disabled. The in-memory diagnostic table physically omits notes. The
executor rejects oversized results and interrupts long queries. For production,
I would run queries in isolated workers with enforced wall-clock and resource
limits and add a serialized response-size cap.

**Evaluation.** The evaluator compares the CLI's status, tables and visible
answer with independent SQL and expected behaviors. It checks that the
returned SQL appears in the trace and reproduces the table. The 41 cases
are development tests on synthetic data. A separate fixture changes both
the dataset and reference date.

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
