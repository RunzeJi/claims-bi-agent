-- Hand-written oracle. Run against the original, unmodified claims database.
-- The runner supplies the single reference date in eval_input(as_of).
CREATE TEMP VIEW expected_claims AS
SELECT *
FROM (
    SELECT c.*, row_number() OVER (
        PARTITION BY claim_id ORDER BY loaded_at DESC NULLS LAST
    ) AS version_number
    FROM claim c
)
WHERE version_number = 1;

CREATE TEMP VIEW expected_approved AS
SELECT c.*
FROM expected_claims c, eval_input e
WHERE c.approved_on IS NOT NULL
  AND c.voided_on IS NULL
  AND c.visit_date <= e.as_of;

-- case: drug_count
SELECT count(*) FROM drug;

-- case: previous_month
SELECT count(*) FROM expected_approved, eval_input
WHERE visit_date >= date_trunc('month', as_of) - INTERVAL '1 month'
  AND visit_date < date_trunc('month', as_of);

-- case: twelve_months
SELECT strftime(visit_date, '%Y-%m'), round(sum(claim_amt / currency_rate), 2)
FROM expected_approved, eval_input
WHERE visit_date >= date_trunc('month', as_of) - INTERVAL '12 months'
  AND visit_date < date_trunc('month', as_of)
GROUP BY 1 ORDER BY 1;

-- case: average_by_country
SELECT coalesce(p.country_code, 'Unknown'), round(avg(c.claim_amt / c.currency_rate), 2)
FROM expected_approved c
LEFT JOIN provider p ON c.provider_id = p.provider_id
GROUP BY 1;

-- case: top_providers
SELECT p.name, round(sum(c.claim_amt / c.currency_rate), 2) AS amount
FROM expected_approved c
JOIN provider p ON c.provider_id = p.provider_id
GROUP BY p.provider_id, p.name
ORDER BY amount DESC, p.name
LIMIT 10;

-- case: top_provider_groups_including_unknown
SELECT coalesce(p.name, 'Unknown') AS name, round(sum(c.claim_amt / c.currency_rate), 2) AS amount
FROM expected_approved c
LEFT JOIN provider p ON c.provider_id = p.provider_id
GROUP BY p.provider_id, p.name
ORDER BY amount DESC, name
LIMIT 10;

-- case: provider_types
SELECT coalesce(l.descr, 'Unknown'), count(DISTINCT p.provider_id)
FROM provider p
LEFT JOIN lookup l ON l.type = 'PROVIDER_TYPE' AND lpad(cast(p.type AS VARCHAR), 3, '0') = l.value
GROUP BY 1;

-- case: top_diagnoses
SELECT i.icd_code, count(DISTINCT a.claim_id) AS claims
FROM expected_approved a
JOIN claim_diagnosis d ON d.claim_id = a.claim_id
JOIN ref_icd i ON i.icd_id = d.icd_id
GROUP BY 1
ORDER BY claims DESC, i.icd_code
LIMIT 10;

-- case: top_specialty
SELECT l.descr, count(*) AS visits
FROM expected_approved c
JOIN doctor d ON try_cast(trim(c.doctor_id) AS BIGINT) = d.doctor_id
JOIN lookup l ON l.type = 'SPECIALTY' AND l.value = d.specialty
GROUP BY 1
ORDER BY visits DESC, l.descr
LIMIT 1;

-- case: singapore_malaysia
SELECT strftime(c.visit_date, '%Y-%m'), p.country_code,
       round(sum(c.claim_amt / c.currency_rate), 2), count(*)
FROM expected_approved c
JOIN provider p ON p.provider_id = c.provider_id
CROSS JOIN eval_input e
WHERE p.country_code IN ('SG', 'MY')
  AND c.visit_date >= date_trunc('month', e.as_of) - INTERVAL '6 months'
  AND c.visit_date < date_trunc('month', e.as_of)
GROUP BY 1, 2 ORDER BY 1, 2;

-- case: rejected_quarter
SELECT count(*) FROM expected_claims, eval_input
WHERE rejected_on IS NOT NULL AND approved_on IS NULL AND voided_on IS NULL
  AND visit_date >= date_trunc('quarter', as_of) - INTERVAL '3 months'
  AND visit_date < date_trunc('quarter', as_of);

-- case: all_approved
SELECT count(*) FROM expected_approved;

-- case: last_quarter
SELECT count(*) FROM expected_approved, eval_input
WHERE visit_date >= date_trunc('quarter', as_of) - INTERVAL '3 months'
  AND visit_date < date_trunc('quarter', as_of);

-- case: three_months
SELECT count(*) FROM expected_approved, eval_input
WHERE visit_date >= date_trunc('month', as_of) - INTERVAL '3 months'
  AND visit_date < date_trunc('month', as_of);

-- case: rejection_reasons
SELECT count(*) FROM expected_claims, eval_input
WHERE rejected_on IS NOT NULL AND approved_on IS NULL AND voided_on IS NULL
  AND visit_date <= as_of;

-- case: voided_claims
SELECT count(*) FROM expected_claims, eval_input
WHERE voided_on IS NOT NULL AND visit_date <= as_of;

-- case: future_visits
SELECT count(*) FROM expected_claims, eval_input
WHERE approved_on IS NOT NULL AND voided_on IS NULL AND visit_date > as_of;

-- case: pending_claims
SELECT count(*) FROM expected_claims, eval_input
WHERE approved_on IS NULL AND rejected_on IS NULL AND voided_on IS NULL AND visit_date <= as_of;

-- case: latest_state_breakdown
SELECT CASE WHEN c.voided_on IS NOT NULL THEN 'voided'
            WHEN c.approved_on IS NOT NULL THEN 'approved'
            WHEN c.rejected_on IS NOT NULL THEN 'rejected' ELSE 'pending' END AS status,
       count(*)
FROM expected_claims c CROSS JOIN eval_input e
WHERE c.visit_date <= e.as_of GROUP BY 1;

-- case: approved_by_visit_type
SELECT c.visit_type, count(*) FROM expected_approved c GROUP BY 1;

-- case: approved_sgd
SELECT round(sum(claim_amt / currency_rate), 2) FROM expected_approved;

-- case: singapore_total
SELECT round(sum(c.claim_amt / c.currency_rate), 2)
FROM expected_approved c
JOIN provider p ON p.provider_id = c.provider_id
WHERE p.country_code = 'SG';

-- case: unknown_count
SELECT count(*) FROM expected_approved c
LEFT JOIN provider p ON c.provider_id = p.provider_id
WHERE p.provider_id IS NULL;

-- case: unknown_specialty
SELECT count(*) FROM expected_approved c
LEFT JOIN doctor d ON try_cast(c.doctor_id AS BIGINT) = d.doctor_id
LEFT JOIN lookup l ON l.type = 'SPECIALTY' AND l.value = d.specialty
WHERE l.descr IS NULL;

-- case: known_country_inventory
SELECT count(*) FROM provider WHERE country_code = 'MY';

-- case: claims_with_drugs
SELECT count(*) FROM expected_approved c
WHERE EXISTS (SELECT 1 FROM claim_drug d WHERE d.claim_id = c.claim_id);

-- case: claims_with_two_diagnoses
SELECT count(*)
FROM (
    SELECT a.claim_id
    FROM expected_approved a
    JOIN claim_diagnosis d ON a.claim_id = d.claim_id
    GROUP BY a.claim_id HAVING count(DISTINCT d.icd_id) >= 2
);

-- case: january_visits
SELECT count(*) FROM expected_approved
WHERE visit_date >= DATE '2026-01-01' AND visit_date < DATE '2026-02-01';

-- case: earliest_known
SELECT min(visit_date) FROM expected_approved;

-- case: active_currencies
SELECT count(DISTINCT currency_code) FROM expected_approved;

-- case: distinct_providers
SELECT count(DISTINCT provider_id) FROM provider;

-- case: defined_unusual
SELECT count(*) FROM expected_approved, eval_input
WHERE visit_date >= date_trunc('month', as_of) - INTERVAL '1 month'
  AND visit_date < date_trunc('month', as_of)
  AND claim_amt / currency_rate > 500;
