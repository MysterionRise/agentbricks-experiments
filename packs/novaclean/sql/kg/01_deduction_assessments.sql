-- Every deduction with its evidence and a rule-based verdict.
-- The evidence comes from documents, not from the remittance feed: the claimed
-- rate from the retailer's notice, the agreed rate from the signed deal sheet,
-- the cap, exemption clause and dispute window from the trade agreement, all as
-- extracted by ai_extract. Rules mirror policy manual 04 (deduction SOP) and 05
-- (OTIF programme); approval follows 06 (approval matrix).
WITH d AS (
  SELECT d.*, r.retailer_name
  FROM {{catalog}}.{{schema}}.deductions d
  JOIN {{catalog}}.{{schema}}.retailers r USING (retailer_id)
),
asof AS (SELECT MAX(as_of) AS as_of FROM {{catalog}}.{{schema}}.business_date),
dup AS (
  SELECT a.deduction_id, MIN_BY(b.deduction_id, b.deduction_date) AS duplicate_of,
         MIN_BY(CONCAT(nb.period_start, ' to ', nb.period_end), b.deduction_date) AS dup_period
  FROM d a
  JOIN {{catalog}}.{{schema}}.deduction_notices na ON na.deduction_id = a.deduction_id
  JOIN d b ON b.promo_id = a.promo_id AND b.deduction_id <> a.deduction_id
          AND (b.deduction_date < a.deduction_date
               OR (b.deduction_date = a.deduction_date AND b.deduction_id < a.deduction_id))
  JOIN {{catalog}}.{{schema}}.deduction_notices nb ON nb.deduction_id = b.deduction_id
  WHERE a.reason_code = 'PROMO'
    AND na.period_start <= nb.period_end AND nb.period_start <= na.period_end
  GROUP BY a.deduction_id
),
closure AS (
  SELECT d.deduction_id, dc.dc_name, dl.week_start,
         c.reason AS closure_reason, c.notified_date
  FROM d
  JOIN {{catalog}}.{{schema}}.deliveries dl ON dl.delivery_id = d.delivery_id
  JOIN {{catalog}}.{{schema}}.retailer_dcs dc ON dc.dc_id = dl.dc_id
  LEFT JOIN {{catalog}}.{{schema}}.dc_closures c
    ON c.dc_id = dl.dc_id AND dl.week_start BETWEEN c.start_date AND c.end_date
  WHERE d.reason_code = 'OTIF_FINE'
),
judged AS (
  SELECT d.deduction_id, d.retailer_name, d.reason_code, d.deduction_date, d.amount_gbp,
         d.promo_id, d.notice_path,
         n.claimed_rate_pct, s.agreed_funding_pct AS agreed_rate_pct,
         ag.promo_funding_cap_pct AS funding_cap_pct, ag.agreement_id,
         ag.otif_exemption, COALESCE(ag.dispute_window_days, 60) AS window_days,
         dup.duplicate_of, dup.dup_period,
         cl.dc_name, cl.week_start, cl.closure_reason, cl.notified_date,
         n.period_start, n.period_end,
         CASE
           WHEN d.reason_code = 'PROMO' AND dup.duplicate_of IS NOT NULL THEN 'INVALID_DUPLICATE'
           WHEN d.reason_code = 'PROMO' AND n.claimed_rate_pct > s.agreed_funding_pct + 0.001
             THEN 'INVALID_OVERCLAIM'
           WHEN d.reason_code = 'PROMO' AND s.promo_id IS NOT NULL THEN 'VALID'
           WHEN d.reason_code = 'OTIF_FINE' AND cl.closure_reason IS NOT NULL
                AND (ag.otif_exemption ILIKE '%closure%' OR ag.otif_exemption ILIKE '%disruption%')
             THEN 'INVALID_EXEMPT_OTIF'
           WHEN d.reason_code = 'OTIF_FINE' THEN 'VALID'
           WHEN d.reason_code = 'LISTING_FEE' THEN 'VALID'
           ELSE 'NEEDS_REVIEW'
         END AS verdict
  FROM d
  LEFT JOIN {{catalog}}.{{schema}}.deduction_notices n ON n.deduction_id = d.deduction_id
  LEFT JOIN {{catalog}}.{{schema}}.deal_sheet_terms s ON s.promo_id = d.promo_id
  LEFT JOIN {{catalog}}.{{schema}}.agreement_terms ag ON ag.retailer_name = d.retailer_name
  LEFT JOIN dup ON dup.deduction_id = d.deduction_id
  LEFT JOIN closure cl ON cl.deduction_id = d.deduction_id
),
valued AS (
  SELECT j.*,
         ROUND(CASE j.verdict
           WHEN 'INVALID_DUPLICATE' THEN j.amount_gbp
           WHEN 'INVALID_OVERCLAIM' THEN j.amount_gbp * (1 - j.agreed_rate_pct / j.claimed_rate_pct)
           WHEN 'INVALID_EXEMPT_OTIF' THEN j.amount_gbp
           ELSE 0 END, 2) AS recoverable_gbp,
         DATE_ADD(j.deduction_date, j.window_days) AS dispute_deadline,
         DATEDIFF(DATE_ADD(j.deduction_date, j.window_days), (SELECT as_of FROM asof)) AS days_left
  FROM judged j
),
approver AS (
  SELECT v.deduction_id, m.role AS approver_role
  FROM valued v
  JOIN {{catalog}}.{{schema}}.approval_matrix m
    ON m.approval_limit_gbp >= v.recoverable_gbp OR m.approval_limit_gbp IS NULL
  WHERE v.recoverable_gbp > 0
  QUALIFY ROW_NUMBER() OVER (PARTITION BY v.deduction_id ORDER BY m.approval_rank) = 1
)
SELECT v.deduction_id, v.retailer_name, v.reason_code, v.deduction_date, v.amount_gbp,
       v.promo_id, v.claimed_rate_pct, v.agreed_rate_pct, v.funding_cap_pct, v.duplicate_of,
       v.dc_name, v.closure_reason, v.verdict, v.recoverable_gbp, v.dispute_deadline,
       v.days_left,
       v.verdict LIKE 'INVALID%' AND v.days_left >= 0 AS disputable,
       a.approver_role,
       CASE v.verdict
         WHEN 'INVALID_DUPLICATE' THEN CONCAT(
           'The notice claims ', v.period_start, ' to ', v.period_end, ' of ', v.promo_id,
           ', a period already claimed in ', v.duplicate_of, ' (', v.dup_period, '). ',
           'Notice: ', v.notice_path, '. A duplicate is invalid in full (policy 04).')
         WHEN 'INVALID_OVERCLAIM' THEN CONCAT(
           'The notice applies ', v.claimed_rate_pct, '% but the signed deal sheet for ', v.promo_id,
           ' agrees ', v.agreed_rate_pct, '% (agreement ', v.agreement_id, ' caps funding at ',
           v.funding_cap_pct, '%). Notice: ', v.notice_path, '; deal sheet: deal_sheets/',
           v.promo_id, '.pdf. The excess is recoverable (policy 04).')
         WHEN 'INVALID_EXEMPT_OTIF' THEN CONCAT(
           'OTIF fine for a delivery to ', v.dc_name, ' in the week of ', v.week_start,
           ', while the retailer had closed the DC (', v.closure_reason, ', notified ',
           v.notified_date, '). Agreement ', v.agreement_id, ' clause 7.3: ', v.otif_exemption)
         WHEN 'VALID' THEN 'Consistent with the signed documents.'
         ELSE 'Needs a person: no notice or deal sheet to check it against (policy 04 evidence pack).'
       END AS evidence
FROM valued v
LEFT JOIN approver a USING (deduction_id)
