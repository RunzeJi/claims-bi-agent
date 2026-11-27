CREATE TABLE lookup (type VARCHAR, value VARCHAR, descr VARCHAR);
CREATE TABLE provider (provider_id BIGINT, name VARCHAR, type BIGINT, country_code VARCHAR, region VARCHAR);
CREATE TABLE doctor (doctor_id BIGINT, name VARCHAR, specialty VARCHAR);
CREATE TABLE ref_icd (icd_id BIGINT, icd_code VARCHAR, descr VARCHAR);
CREATE TABLE drug (drug_id BIGINT, name VARCHAR, type VARCHAR);
CREATE TABLE claim (
  claim_id BIGINT, provider_id BIGINT, doctor_id VARCHAR, visit_date DATE,
  approved_on TIMESTAMP, rejected_on TIMESTAMP, voided_on TIMESTAMP,
  currency_code VARCHAR, currency_rate DOUBLE,
  claim_amt DECIMAL(18,2), grand_total DECIMAL(18,2), visit_type VARCHAR, loaded_at TIMESTAMP);
CREATE TABLE claim_diagnosis (claim_id BIGINT, icd_id BIGINT, diagnosis_note VARCHAR);
CREATE TABLE claim_drug (claim_id BIGINT, drug_id BIGINT, qty INTEGER, cost DECIMAL(18,2));
