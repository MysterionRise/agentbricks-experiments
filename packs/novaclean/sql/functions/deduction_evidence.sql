CREATE OR REPLACE FUNCTION {{catalog}}.{{schema}}.deduction_evidence(
  deduction_ref STRING COMMENT 'Deduction reference, for example DD-MAXI-00111'
)
RETURNS TABLE (
  deduction_id STRING, retailer_name STRING, reason_code STRING, deduction_date DATE,
  amount_gbp DOUBLE, promo_id STRING, claimed_rate_pct DOUBLE, agreed_rate_pct DOUBLE,
  funding_cap_pct DOUBLE, duplicate_of STRING, dc_name STRING, closure_reason STRING,
  verdict STRING, recoverable_gbp DOUBLE, dispute_deadline DATE, days_left INT,
  disputable BOOLEAN, approver_role STRING, evidence STRING
)
COMMENT 'The evidence for one deduction: what the retailer claimed on its notice, what the signed deal sheet and trade agreement allow, any DC closure or earlier claim that overlaps, the verdict, the recoverable amount, the dispute deadline and the role that must approve a dispute.'
RETURN
  SELECT deduction_id, retailer_name, reason_code, deduction_date, amount_gbp, promo_id,
         claimed_rate_pct, agreed_rate_pct, funding_cap_pct, duplicate_of, dc_name,
         closure_reason, verdict, recoverable_gbp, dispute_deadline, days_left, disputable,
         approver_role, evidence
  FROM {{catalog}}.{{schema}}.deduction_assessments
  WHERE deduction_id = upper(trim(deduction_ref))
