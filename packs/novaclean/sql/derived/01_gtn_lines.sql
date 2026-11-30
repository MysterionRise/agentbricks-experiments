-- The gross-to-net bridge per retailer, category and week; one row per line.
-- Promo funding and growth rebates come from finance accruals. A promo deduction
-- settles its promotion's accrual in date order; only the part above what is left
-- of the accrual (an over-claim, a duplicate) hits the bridge as
-- UNRESOLVED_DEDUCTIONS. OTIF fines and other deductions hit it in full.
-- Deductions book to the Monday of the week they fall in.
WITH sales AS (
  SELECT s.retailer_id, p.category_id, s.week_start,
         SUM(s.gross_sales_gbp) AS gross, SUM(s.off_invoice_gbp) AS off_invoice
  FROM {{catalog}}.{{schema}}.sell_in_weekly s
  JOIN {{catalog}}.{{schema}}.products p USING (sku)
  GROUP BY ALL
),
accrued AS (
  SELECT retailer_id, category_id, week_start, accrual_type AS line, -SUM(accrual_gbp) AS amount
  FROM {{catalog}}.{{schema}}.trade_accruals
  GROUP BY ALL
),
promo_accrual AS (
  SELECT promo_id, SUM(accrual_gbp) AS accrual
  FROM {{catalog}}.{{schema}}.trade_accruals
  WHERE accrual_type = 'PROMO_FUNDING'
  GROUP BY promo_id
),
promo_claims AS (
  SELECT d.*,
         SUM(d.amount_gbp) OVER (
           PARTITION BY d.promo_id ORDER BY d.deduction_date, d.deduction_id
           ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
         ) AS claimed_to_date
  FROM {{catalog}}.{{schema}}.deductions d
  WHERE d.reason_code = 'PROMO'
),
unresolved AS (
  SELECT c.retailer_id, c.category_id,
         DATE_TRUNC('WEEK', c.deduction_date)::DATE AS week_start,
         'UNRESOLVED_DEDUCTIONS' AS line,
         -SUM(c.amount_gbp - GREATEST(0, LEAST(
             c.amount_gbp,
             COALESCE(a.accrual, 0) - (c.claimed_to_date - c.amount_gbp)
         ))) AS amount
  FROM promo_claims c
  LEFT JOIN promo_accrual a USING (promo_id)
  GROUP BY ALL
),
other AS (
  SELECT retailer_id, category_id,
         DATE_TRUNC('WEEK', deduction_date)::DATE AS week_start,
         CASE reason_code WHEN 'OTIF_FINE' THEN 'OTIF_FINES' ELSE 'OTHER_DEDUCTIONS' END AS line,
         -SUM(amount_gbp) AS amount
  FROM {{catalog}}.{{schema}}.deductions
  WHERE reason_code <> 'PROMO'
  GROUP BY ALL
)
SELECT retailer_id, category_id, week_start, line, ROUND(SUM(amount), 2) AS amount_gbp
FROM (
  SELECT retailer_id, category_id, week_start, 'GROSS_SALES' AS line, gross AS amount FROM sales
  UNION ALL
  SELECT retailer_id, category_id, week_start, 'OFF_INVOICE', -off_invoice FROM sales
  UNION ALL SELECT * FROM accrued
  UNION ALL SELECT * FROM unresolved
  UNION ALL SELECT * FROM other
)
GROUP BY ALL
