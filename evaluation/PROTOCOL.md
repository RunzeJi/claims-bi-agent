# Evaluation and release acceptance

## What the assignment measures

The CLI is evaluated end to end. The reference SQL is written independently
against the raw database. Each test checks:

1. **Data and provenance.** The expected response status, all expected cells,
   grouping and ranking order where applicable, and whether the returned SQL
   appears in the trace and reproduces the returned table.
2. **Visible answer.** An independent reader extracts the metric labels and
   values from the user-facing `answer` field. It compares those facts with the
   reference result and checks the values against the returned table. For
   refusals and clarification, the expected reason is checked separately.
3. **End to end.** A question passes only if both checks pass.

The 40 scenarios include the published task shapes, additional metrics and
failure cases, and repeated questions with changed reference dates. Undefined
anomaly and unavailable member-identity cases must stop before an SQL tool call.
Defined-anomaly and provider-identity cases check that valid requests still run. They use the
supplied synthetic database and are development regressions. The separate
small database used by the unit tests exercises known edge cases. The
results do not establish a population accuracy rate. The text checker checks
observable facts and a short reason rubric, and does not grade all assumptions,
free-text nuance, or user experience.

## Proposed production gate

**Collect a blind test set.** Start with at least 200 representative,
de-identified questions sampled across actual users, metric families,
languages and date ranges. Include uncommon high-impact reports, ambiguous
questions, unavailable data and requests that must be refused. Keep near
duplicates together and split by time or customer where feasible. Hold out the
entire acceptance set from prompt design. Freeze the model version, business
definitions and data snapshot for each run. Have business owners sign off
on the reference answers, acceptable assumptions and correct refusal or
clarification behavior before seeing model output.

**Grade the whole interaction.** Show reviewers the exact response a customer
sees, including units, time window, assumptions and follow-up questions. Mark
an answerable customer task correct only if it resolves the request with the
right facts and context. Count avoidable clarifications, unjustified refusals
and timeouts as failures. Evaluate ambiguous and unsupported tasks against
their required clarification or escalation. Record customer-facing outcomes and
SQL correctness separately. Have a second reviewer adjudicate disagreements.

**Apply the acceptance threshold.** Require at least 95% end-to-end accuracy
across held-out tasks and at least 95% correct resolution among answerable
tasks. Report the denominators, confidence intervals and per-category scores.
For a high-stakes release, require the one-sided 95% confidence lower bound to
meet the accuracy target, and increase the sample if uncertainty is too large.
Track answer coverage separately so over-refusal cannot inflate readiness.
Any confirmed access to protected data or database mutation blocks release
regardless of aggregate accuracy.

**Validate usability and operations.** Ask representative users to complete
common tasks without coaching and record task completion, time to a usable
answer, and confusion about metrics or assumptions. Agree with the team on
latency and reliability targets and test them under expected load. Start with
a monitored pilot, sample interactions for reviewer audit, and enable rollback
when quality, safety, or reliability drops below the agreed thresholds.
