-- Trusted setup. The supplied catalog is attached read-only and detached before
-- any submitted SQL can run. Sensitive diagnosis notes are never copied.
CREATE TABLE lookup AS
SELECT type, value, CASE WHEN count(DISTINCT descr) = 1 THEN min(descr) END AS descr
FROM supplied.main.lookup
GROUP BY type, value;

CREATE TABLE provider AS
WITH types AS (
    SELECT try_cast(value AS BIGINT) AS code,
           CASE WHEN count(DISTINCT descr) = 1 THEN min(descr) END AS descr
    FROM lookup
    WHERE type = 'PROVIDER_TYPE'
    GROUP BY 1
)
SELECT DISTINCT p.*, coalesce(t.descr, 'Unknown') AS type_description
FROM supplied.main.provider p
LEFT JOIN types t ON p.type = t.code;

CREATE TABLE doctor AS
SELECT DISTINCT d.*, coalesce(l.descr, 'Unknown') AS specialty_description
FROM supplied.main.doctor d
LEFT JOIN lookup l ON l.type = 'SPECIALTY' AND l.value = d.specialty;

CREATE TABLE ref_icd AS SELECT DISTINCT * FROM supplied.main.ref_icd;
CREATE TABLE drug AS SELECT DISTINCT * FROM supplied.main.drug;

CREATE TABLE claim_diagnosis AS
SELECT DISTINCT claim_id, icd_id FROM supplied.main.claim_diagnosis;

-- Repeated drug lines may legitimately represent separate items.
CREATE TABLE claim_drug AS SELECT * FROM supplied.main.claim_drug;

CREATE TEMP TABLE latest_claim_versions AS
SELECT DISTINCT *
FROM supplied.main.claim
QUALIFY dense_rank() OVER (
    PARTITION BY claim_id ORDER BY loaded_at DESC NULLS LAST
) = 1;

CREATE TABLE claim AS
WITH providers AS (
    SELECT provider_id,
           CASE WHEN count(*) = 1 THEN min(name) END AS name,
           CASE WHEN count(*) = 1 THEN min(country_code) END AS country_code,
           CASE WHEN count(*) = 1 THEN min(type_description) END AS type_description
    FROM provider
    GROUP BY provider_id
),
doctors AS (
    SELECT doctor_id, CASE WHEN count(*) = 1 THEN min(specialty_description) END AS specialty
    FROM doctor
    GROUP BY doctor_id
)
SELECT c.* EXCLUDE (doctor_id, provider_id),
       c.provider_id AS raw_provider_id,
       p.provider_id AS provider_id,
       try_cast(trim(c.doctor_id) AS BIGINT) AS doctor_id,
       CASE
           WHEN voided_on IS NOT NULL THEN 'voided'
           WHEN approved_on IS NOT NULL THEN 'approved'
           WHEN rejected_on IS NOT NULL THEN 'rejected'
           ELSE 'pending'
       END AS status,
       CASE WHEN currency_rate > 0 AND isfinite(currency_rate)
            THEN claim_amt / currency_rate END AS claim_amount_sgd,
       coalesce(nullif(trim(p.name), ''), 'Unknown') AS provider_name,
       coalesce(nullif(upper(trim(p.country_code)), ''), 'Unknown') AS provider_country,
       coalesce(p.type_description, 'Unknown') AS provider_type,
       coalesce(d.specialty, 'Unknown') AS doctor_specialty
FROM latest_claim_versions c
LEFT JOIN providers p USING (provider_id)
LEFT JOIN doctors d ON try_cast(trim(c.doctor_id) AS BIGINT) = d.doctor_id;
