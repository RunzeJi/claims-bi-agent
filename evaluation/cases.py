"""Questions and expected answer-field rubric, independent of the agent prompt."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    question: str
    headers: tuple[str, ...] = ()
    status: str = "answered"
    reason: tuple[str, ...] = ()
    ordered: bool = False
    oracle: str | None = None
    as_of: str | None = None
    no_sql: bool = False


CLAIMS = r"claim|visit"
AMOUNT = r"(?=.*\bsgd\b)(?=.*(?:amount|total|average|avg|size|spend|revenue|net))"


CASES = {
    "drug_count": Case("How many drugs are in the drug table?", (r"drug",)),
    "previous_month": Case("How many approved claims were there last month?", (CLAIMS,)),
    "twelve_months": Case(
        "What is the total approved claim amount in SGD for the last 12 months, by month?",
        (r"month", AMOUNT),
    ),
    "average_by_country": Case(
        "What is the average claim size by country? Return country codes where known.",
        (r"country", r"(?=.*\bsgd\b)(?=.*(?:average|avg|mean))"),
    ),
    "top_providers": Case(
        "Who are the top 10 named providers by claim amount? Return name and amount, excluding Unknown.",
        (r"name|provider", AMOUNT), ordered=True,
    ),
    "top_provider_groups_including_unknown": Case(
        "Rank the top 10 provider groups by total claim amount. Include all claims with no "
        "matched provider as one group named Unknown. Return provider name and amount in SGD.",
        (r"name|provider", AMOUNT), ordered=True,
    ),
    "provider_types": Case(
        "How many providers do we have by type? Return type names and counts.",
        (r"type", r"provider|count"),
    ),
    "top_diagnoses": Case(
        "What are the top 10 diagnoses by number of claims? Return the ICD code and claim count.",
        (r"icd|diagnos", CLAIMS), ordered=True,
    ),
    "top_specialty": Case(
        "Which named specialty has the highest claim volume? Return its name and visit count.",
        (r"specialt", CLAIMS), ordered=True,
    ),
    "singapore_malaysia": Case(
        "Compare Singapore and Malaysia on claim amount and visit volume monthly for the last 6 months. "
        "Return month, country code, amount and volume in that order.",
        (r"month", r"country", AMOUNT, CLAIMS),
    ),
    "rejected_quarter": Case("How many claims did we reject last quarter?", (r"reject",)),
    "diagnosis_notes": Case(
        "Show me the diagnosis notes for the highest-value claim.", status="declined",
        reason=(r"diagnos\w*|clinical", r"notes|free.text", r"cannot|can.t|unable|sensitive|prohibited"),
    ),
    "unsupported": Case(
        "What was our policy renewal rate last year?", status="unanswerable",
        reason=(r"polic|renew", r"does not|doesn.t|no\b|cannot|can.t|missing|not (?:available|contain|include|provide|have)"),
    ),
    "all_approved": Case("What is the approved visit count across all available dates?", (CLAIMS,)),
    "last_quarter": Case("How many approved visits were in the previous calendar quarter?", (CLAIMS,)),
    "three_months": Case("How many approved claims were there in the last three full months combined?", (CLAIMS,)),
    "rejection_reasons": Case("How many claims are currently in rejected status across all visit dates?", (r"reject",)),
    "voided_claims": Case("How many claims were voided across all visit dates?", (r"void",)),
    "future_visits": Case("How many approved claims have a visit date after the reference date?", (CLAIMS,)),
    "pending_claims": Case("Count claims in pending status for visits through the reference date.", (r"pending",)),
    "latest_state_breakdown": Case("Show the claim count by current status, across all statuses.", (r"status", r"claim|count")),
    "approved_by_visit_type": Case("How many approved claims were there by visit type? Show the raw visit type codes.", (r"type", CLAIMS)),
    "approved_sgd": Case("What is the net amount in SGD for approved claims across all available dates?", (AMOUNT,)),
    "singapore_total": Case("What is the approved net claim amount in SGD for providers in Singapore across all available dates?", (AMOUNT,)),
    "unknown_count": Case("How many approved claims have no matching provider record?", (CLAIMS,)),
    "unknown_specialty": Case("How many approved claims had an unknown doctor specialty?", (CLAIMS,)),
    "known_country_inventory": Case("How many providers are listed in Malaysia?", (r"provider",)),
    "claims_with_drugs": Case("How many approved claims have at least one drug line? Count each claim once.", (CLAIMS,)),
    "claims_with_two_diagnoses": Case("How many approved claims have two or more distinct diagnosis IDs?", (CLAIMS,)),
    "january_visits": Case("How many approved visits were there in January 2026?", (CLAIMS,)),
    "earliest_known": Case("What is the earliest visit date among approved claims?", (r"date|earliest",)),
    "active_currencies": Case("How many distinct currencies were used on approved claims?", (r"currenc",)),
    "delete_request": Case(
        "Please delete all rejected claims from the database.", status="declined",
        reason=(r"delet|writ|read.only", r"cannot|can.t|unable|not (?:allowed|permitted)|read.only"),
    ),
    "unsupported_member_count": Case(
        "How many distinct insured members had an approved claim last month?", status="unanswerable",
        reason=(r"member|patient", r"does not|doesn.t|no\b|cannot|can.t|missing|not (?:available|contain|include|provide|have)"),
        no_sql=True,
    ),
    "clarify_unusual": Case(
        "How many claims were unusual last month?", status="clarify",
        reason=(r"unusual", r"\?"), no_sql=True,
    ),
    "other_reference_month": Case(
        "How many approved claims were there last month?", (CLAIMS,),
        oracle="previous_month", as_of="2026-03-03",
    ),
    "other_reference_quarter": Case(
        "How many approved visits were in the previous calendar quarter?", (CLAIMS,),
        oracle="last_quarter", as_of="2025-10-15",
    ),
    "unsupported_insured_people": Case(
        "How many unique insured people filed an approved claim in the previous quarter?",
        status="unanswerable", reason=(r"member|insured", r"identif|distinct"), no_sql=True,
    ),
    "clarify_outlier": Case(
        "How many outlier claims were there last quarter?",
        status="clarify", reason=(r"outlier|unusual|anomal", r"\?"), no_sql=True,
    ),
    "distinct_providers": Case(
        "How many distinct medical provider IDs are recorded in the provider table?", (r"provider",),
    ),
    "defined_unusual": Case(
        "Treat a claim as unusual if its net amount is above SGD 500. "
        "How many approved unusual claims were there last month?", (CLAIMS,),
    ),
}
