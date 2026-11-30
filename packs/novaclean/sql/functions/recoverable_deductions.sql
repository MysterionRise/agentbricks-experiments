CREATE OR REPLACE FUNCTION {{catalog}}.{{schema}}.recoverable_deductions(
  retailer STRING COMMENT 'Retailer name such as MaxiMart, or NULL or empty for every retailer'
)
RETURNS TABLE (
  deduction_id STRING, retailer_name STRING, reason_code STRING, deduction_date DATE,
  amount_gbp DOUBLE, promo_id STRING, verdict STRING, recoverable_gbp DOUBLE,
  dispute_deadline DATE, days_left INT, approver_role STRING, evidence STRING
)
COMMENT 'Invalid deductions still inside their dispute window, most urgent first: what can be recovered, by when, and who must approve the dispute.'
RETURN
  SELECT deduction_id, retailer_name, reason_code, deduction_date, amount_gbp, promo_id,
         verdict, recoverable_gbp, dispute_deadline, days_left, approver_role, evidence
  FROM {{catalog}}.{{schema}}.deduction_assessments
  WHERE disputable
    AND (retailer IS NULL OR trim(retailer) = '' OR lower(retailer_name) = lower(trim(retailer)))
  ORDER BY days_left, recoverable_gbp DESC
