-- Knowledge graph nodes. Ids are typed (type:key) so one table holds them all.
-- People are left out on purpose: names are restricted data (policy 08); the
-- graph links to approval roles instead.
SELECT node_id, node_type, label, source_table FROM (
  SELECT CONCAT('retailer:', retailer_id) AS node_id, 'retailer' AS node_type,
         retailer_name AS label, 'retailers' AS source_table
  FROM {{catalog}}.{{schema}}.retailers
  UNION ALL
  SELECT CONCAT('dc:', dc_id), 'distribution_centre', dc_name, 'retailer_dcs'
  FROM {{catalog}}.{{schema}}.retailer_dcs
  UNION ALL
  SELECT CONCAT('closure:', closure_id), 'dc_closure',
         CONCAT(reason, ' (', start_date, ' to ', end_date, ')'), 'dc_closures'
  FROM {{catalog}}.{{schema}}.dc_closures
  UNION ALL
  SELECT CONCAT('category:', category_id), 'category', category_name, 'categories'
  FROM {{catalog}}.{{schema}}.categories
  UNION ALL
  SELECT CONCAT('brand:', brand_id), 'brand', brand_name, 'brands'
  FROM {{catalog}}.{{schema}}.brands
  UNION ALL
  SELECT CONCAT('promotion:', promo_id), 'promotion', promo_name, 'promotions'
  FROM {{catalog}}.{{schema}}.promotions
  UNION ALL
  SELECT CONCAT('deduction:', deduction_id), 'deduction',
         CONCAT(reason_code, ' ', deduction_id, ' GBP ', FORMAT_NUMBER(amount_gbp, 2)), 'deductions'
  FROM {{catalog}}.{{schema}}.deductions
  UNION ALL
  SELECT CONCAT('delivery:', dl.delivery_id), 'delivery',
         CONCAT('Delivery ', dl.delivery_id, ' week of ', dl.week_start), 'deliveries'
  FROM {{catalog}}.{{schema}}.deliveries dl
  WHERE dl.delivery_id IN (SELECT delivery_id FROM {{catalog}}.{{schema}}.deductions)
  UNION ALL
  SELECT CONCAT('agreement:', agreement_id), 'trade_agreement',
         CONCAT('Joint Trading Agreement with ', retailer_name), 'agreement_terms'
  FROM {{catalog}}.{{schema}}.agreement_terms
  UNION ALL
  SELECT CONCAT('deal_sheet:', promo_id), 'deal_sheet', CONCAT('Deal sheet ', promo_id),
         'deal_sheet_terms'
  FROM {{catalog}}.{{schema}}.deal_sheet_terms
  UNION ALL
  SELECT CONCAT('notice:', deduction_id), 'deduction_notice', CONCAT('Notice ', deduction_id),
         'deduction_notices'
  FROM {{catalog}}.{{schema}}.deduction_notices
  UNION ALL
  SELECT CONCAT('role:', role), 'approval_role', role, 'approval_matrix'
  FROM {{catalog}}.{{schema}}.approval_matrix
  UNION ALL
  SELECT * FROM VALUES
    ('policy:03-promotion-guidelines', 'policy', 'Promotion guidelines', 'corpus'),
    ('policy:04-deduction-management-sop', 'policy', 'Deduction management SOP', 'corpus'),
    ('policy:05-otif-programme', 'policy', 'OTIF programme', 'corpus'),
    ('policy:06-approval-matrix', 'policy', 'Approval matrix', 'corpus'),
    ('policy:10-playbook-maximart', 'policy', 'MaxiMart playbook', 'corpus'),
    ('policy:11-playbook-valudepot', 'policy', 'ValuDepot playbook', 'corpus'),
    ('policy:12-playbook-freshhold', 'policy', 'FreshHold playbook', 'corpus'),
    ('policy:13-playbook-primastore', 'policy', 'PrimaStore playbook', 'corpus')
    AS policy(node_id, node_type, label, source_table)
)
QUALIFY ROW_NUMBER() OVER (PARTITION BY node_id ORDER BY source_table) = 1
