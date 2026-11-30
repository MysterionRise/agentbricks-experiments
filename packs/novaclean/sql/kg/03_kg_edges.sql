-- Knowledge graph edges. Declared edges restate references; inferred edges are
-- rules over the data and the extracted documents, which is where the graph
-- knows more than the foreign keys: overlapping claims, deliveries during a
-- notified DC closure, the policy that governs each deduction, who must approve.
WITH e AS (
  SELECT CONCAT('dc:', dc_id) AS src_id, 'OPERATED_BY' AS rel,
         CONCAT('retailer:', retailer_id) AS dst_id, FALSE AS inferred, 'retailer_dcs' AS source_table
  FROM {{catalog}}.{{schema}}.retailer_dcs
  UNION ALL
  SELECT CONCAT('closure:', closure_id), 'CLOSES', CONCAT('dc:', dc_id), FALSE, 'dc_closures'
  FROM {{catalog}}.{{schema}}.dc_closures
  UNION ALL
  SELECT CONCAT('brand:', brand_id), 'IN_CATEGORY', CONCAT('category:', category_id), FALSE, 'brands'
  FROM {{catalog}}.{{schema}}.brands
  UNION ALL
  SELECT CONCAT('promotion:', promo_id), 'AT_RETAILER', CONCAT('retailer:', retailer_id), FALSE, 'promotions'
  FROM {{catalog}}.{{schema}}.promotions
  UNION ALL
  SELECT CONCAT('promotion:', promo_id), 'PROMOTES', CONCAT('brand:', brand_id), FALSE, 'promotions'
  FROM {{catalog}}.{{schema}}.promotions
  UNION ALL
  SELECT CONCAT('deal_sheet:', promo_id), 'DOCUMENTS', CONCAT('promotion:', promo_id), FALSE, 'deal_sheet_terms'
  FROM {{catalog}}.{{schema}}.deal_sheet_terms
  WHERE promo_id IN (SELECT promo_id FROM {{catalog}}.{{schema}}.promotions)
  UNION ALL
  SELECT CONCAT('deduction:', deduction_id), 'TAKEN_BY', CONCAT('retailer:', retailer_id), FALSE, 'deductions'
  FROM {{catalog}}.{{schema}}.deductions
  UNION ALL
  SELECT CONCAT('deduction:', deduction_id), 'CLAIMS_FOR', CONCAT('promotion:', promo_id), FALSE, 'deductions'
  FROM {{catalog}}.{{schema}}.deductions WHERE promo_id IS NOT NULL
  UNION ALL
  SELECT CONCAT('deduction:', deduction_id), 'CHARGES_FOR', CONCAT('delivery:', delivery_id), FALSE, 'deductions'
  FROM {{catalog}}.{{schema}}.deductions WHERE delivery_id IS NOT NULL
  UNION ALL
  SELECT CONCAT('delivery:', dl.delivery_id), 'DELIVERED_TO', CONCAT('dc:', dl.dc_id), FALSE, 'deliveries'
  FROM {{catalog}}.{{schema}}.deliveries dl
  WHERE dl.delivery_id IN (SELECT delivery_id FROM {{catalog}}.{{schema}}.deductions)
  UNION ALL
  SELECT CONCAT('notice:', n.deduction_id), 'DOCUMENTS', CONCAT('deduction:', n.deduction_id), FALSE,
         'deduction_notices'
  FROM {{catalog}}.{{schema}}.deduction_notices n
  WHERE n.deduction_id IN (SELECT deduction_id FROM {{catalog}}.{{schema}}.deductions)
  UNION ALL
  SELECT CONCAT('agreement:', a.agreement_id), 'GOVERNS', CONCAT('retailer:', r.retailer_id), FALSE,
         'agreement_terms'
  FROM {{catalog}}.{{schema}}.agreement_terms a
  JOIN {{catalog}}.{{schema}}.retailers r ON r.retailer_name = a.retailer_name
  -- inferred ---------------------------------------------------------------
  UNION ALL
  SELECT CONCAT('delivery:', dl.delivery_id), 'DURING_CLOSURE', CONCAT('closure:', c.closure_id), TRUE,
         'rule: delivery week within a notified closure of its DC'
  FROM {{catalog}}.{{schema}}.deliveries dl
  JOIN {{catalog}}.{{schema}}.dc_closures c
    ON c.dc_id = dl.dc_id AND dl.week_start BETWEEN c.start_date AND c.end_date
  WHERE dl.delivery_id IN (SELECT delivery_id FROM {{catalog}}.{{schema}}.deductions)
  UNION ALL
  SELECT CONCAT('deduction:', deduction_id), 'OVERLAPS_CLAIM', CONCAT('deduction:', duplicate_of), TRUE,
         'rule: same promotion, overlapping notice periods'
  FROM {{catalog}}.{{schema}}.deduction_assessments WHERE duplicate_of IS NOT NULL
  UNION ALL
  SELECT CONCAT('deduction:', deduction_id), 'GOVERNED_BY',
         CASE reason_code WHEN 'OTIF_FINE' THEN 'policy:05-otif-programme'
                          ELSE 'policy:04-deduction-management-sop' END,
         TRUE, 'rule: reason code to policy document'
  FROM {{catalog}}.{{schema}}.deductions
  UNION ALL
  SELECT CONCAT('promotion:', p.promo_id), 'GOVERNED_BY', 'policy:03-promotion-guidelines', TRUE,
         'rule: every promotion'
  FROM {{catalog}}.{{schema}}.promotions p
  UNION ALL
  SELECT CONCAT('retailer:', retailer_id), 'HAS_PLAYBOOK',
         CASE retailer_id WHEN 'MAXI' THEN 'policy:10-playbook-maximart'
                          WHEN 'VALU' THEN 'policy:11-playbook-valudepot'
                          WHEN 'FRSH' THEN 'policy:12-playbook-freshhold'
                          ELSE 'policy:13-playbook-primastore' END,
         TRUE, 'rule: retailer to playbook'
  FROM {{catalog}}.{{schema}}.retailers
  UNION ALL
  SELECT CONCAT('deduction:', deduction_id), 'REQUIRES_APPROVAL', CONCAT('role:', approver_role), TRUE,
         'rule: approval matrix on the recoverable amount'
  FROM {{catalog}}.{{schema}}.deduction_assessments WHERE approver_role IS NOT NULL
)
SELECT src_id, rel, dst_id, inferred, source_table FROM e
WHERE src_id IN (SELECT node_id FROM {{catalog}}.{{schema}}.kg_nodes)
  AND dst_id IN (SELECT node_id FROM {{catalog}}.{{schema}}.kg_nodes)
QUALIFY ROW_NUMBER() OVER (PARTITION BY src_id, rel, dst_id ORDER BY source_table) = 1
