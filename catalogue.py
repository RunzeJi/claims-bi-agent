"""The reporting schema and conventions exposed to the model."""

from datetime import date, timedelta


COUNTRY_CODES = {"Singapore": "SG", "Malaysia": "MY", "Indonesia": "ID", "Vietnam": "VN"}


# These are identity fields available in the guarded reporting schema.
# Claim, doctor, and provider IDs cannot identify a distinct insured person.
REPORTING_IDENTIFIERS = {
    "claim": "claim.claim_id",
    "doctor": "doctor.doctor_id",
    "provider": "provider.provider_id",
    "drug": "drug.drug_id",
    "diagnosis": "ref_icd.icd_id",
    "insured_member": None,
    "insurance_policy": None,
}


def months_before(month_start: date, count: int) -> date:
    index = month_start.year * 12 + month_start.month - 1 - count
    year, month = divmod(index, 12)
    return date(year, month + 1, 1)


def get_catalog(as_of: date, *, sgd_only: bool = False) -> dict:
    month = as_of.replace(day=1)
    quarter = as_of.replace(month=((as_of.month - 1) // 3) * 3 + 1, day=1)
    claim_amount_columns = "claim_amount_sgd" if sgd_only else "currency_rate, claim_amt, claim_amount_sgd, grand_total"
    drug_columns = "claim_id, drug_id, qty" if sgd_only else "claim_id, drug_id, qty, cost (line-level local currency)"
    currency_rule = (
        "Report monetary results only in SGD. " if sgd_only else
        "Amounts default to SGD unless the user explicitly requests another output currency. "
        "Local currency amounts are only comparable within a currency. "
    )
    return {
        "reference_date": as_of.isoformat(),
        "time_windows_start_inclusive_end_exclusive": {
            "all_known_visits_end": (as_of + timedelta(days=1)).isoformat(),
            "last_month": [months_before(month, 1).isoformat(), month.isoformat()],
            "last_quarter": [months_before(quarter, 3).isoformat(), quarter.isoformat()],
            "last_3_months": [months_before(month, 3).isoformat(), month.isoformat()],
            "last_6_months": [months_before(month, 6).isoformat(), month.isoformat()],
            "last_12_months": [months_before(month, 12).isoformat(), month.isoformat()],
        },
        "tables": {
            "claim": (
                "One row per claim, latest load. Columns: claim_id, provider_id (matched reporting key), "
                "raw_provider_id, doctor_id (normalized BIGINT), "
                "visit_date DATE, approved_on, rejected_on, voided_on, status, currency_code, "
                f"{claim_amount_columns}, visit_type, loaded_at, provider_name, "
                "provider_country, provider_type, doctor_specialty. Use its populated dimension labels."
            ),
            "provider": "provider_id, name, type BIGINT, type_description, country_code, region.",
            "doctor": "doctor_id, name, specialty, specialty_description.",
            "claim_diagnosis": "claim_id, icd_id. One row per unique pair, may have many diagnoses per claim.",
            "ref_icd": "icd_id, icd_code, descr. Link via claim_diagnosis.icd_id.",
            "claim_drug": f"{drug_columns}. Many lines per claim.",
            "drug": "drug_id, name, type.",
            "lookup": "type, value, descr. Filter type before joining codes; types include VISIT_TYPE and DRUG_TYPE.",
        },
        "coverage_limits": [
            "No diagnosis-note text is available. ICD reference descriptions are standard descriptions of codes.",
            "This is a claims activity dataset. It has no policies, renewals, coverage periods, member IDs, "
            "or member eligibility. Provider IDs identify medical providers only.",
        ],
        "reporting_rules": [
            "For counts, averages and amounts over claims, default to claim.status = 'approved'. Visits = approved claims.",
            "Approved means approved_on present and voided_on absent, including when rejected_on is also present. "
            "Rejected status means rejected_on present, approved_on absent and voided_on absent. "
            "Use visit_date for calendar windows, including rejected claims, unless asked for an event date explicitly.",
            "For the last N complete months, use the first day of the reference month as the exclusive "
            "end and go back N calendar months for the inclusive start. A three-month window is distinct "
            "from the previous calendar quarter. Use >= start and < end. The SQL tool automatically "
            "excludes future visit dates from every claim query unless include_future_visits is true. "
            "Set it to true only for an explicit request for future visits. Use strftime(visit_date, '%Y-%m') for monthly buckets.",
            "Use current latest loaded version even when loaded_at is after reference_date. "
            "Historical state as of a past load timestamp is outside this reporting interface.",
            "Revenue, claim size and billed amount mean net claim amount. "
            f"{currency_rule}In SGD use claim_amount_sgd, already converted per claim. Round SGD aggregates to cents "
            "after calculation. If missing SGD amounts affect the result, disclose the missing count and caveat. "
            "Omit the diagnostic count when there are no missing amounts.",
            "The claim.provider_country and provider.country_code fields store codes, not country names. "
            f"Map a country name to its code before filtering ({', '.join(f'{code}={name}' for name, code in COUNTRY_CODES.items())}). "
            "Retain the literal Unknown in ordinary breakdowns. You may exclude it from rankings if disclosed.",
            "Group provider rankings by provider_id and provider_name. Unmatched claims share a NULL provider_id "
            "and the name Unknown. Use raw_provider_id only for source data checks. "
            "Include all unmatched claims when ranking Unknown as a group. "
            "When asked for the highest named specialty, exclude Unknown and disclose that. "
            "For provider inventory use the provider table, not activity in claim.",
            "For diagnosis rankings count unique claims per icd_id (use COUNT(DISTINCT claim.claim_id)). "
            "Diagnoses can overlap; disclose that groups are not additive. Retain Unknown for a full breakdown.",
            "Avoid fan-out: for filtering by drugs or diagnoses use EXISTS or a distinct claim_id subquery. "
            "Drug line measures use claim_drug line grain; never sum a claim amount across duplicated join rows.",
        ],
    }
