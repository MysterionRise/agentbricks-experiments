-- Post-event evaluation, one row per promotion. Incremental units are scanned
-- units above baseline during the promotion; the dip is baseline units lost in
-- the four weeks after it (weeks with no other promotion). Gross profit uses each
-- SKU's list price less standard cost; funding is the deal sheet's agreed rate on
-- the promoted gross sales shipped.
WITH promo_skus AS (
  SELECT DISTINCT promo_id, retailer_id, sku
  FROM {{catalog}}.{{schema}}.pos_weekly
  WHERE promo_id IS NOT NULL
),
per_sku AS (
  SELECT k.promo_id, k.sku,
         SUM(CASE WHEN s.promo_id = k.promo_id THEN s.units_sold ELSE 0 END) AS promo_units,
         SUM(CASE WHEN s.promo_id = k.promo_id THEN s.baseline_units ELSE 0 END) AS base_units,
         SUM(CASE WHEN s.promo_id = k.promo_id THEN s.units_sold - s.baseline_units ELSE 0 END) AS incr,
         SUM(CASE WHEN s.promo_id IS NULL AND s.week_start > p.end_week
                       AND s.week_start <= DATE_ADD(p.end_week, 28)
                  THEN s.baseline_units - s.units_sold ELSE 0 END) AS dip
  FROM promo_skus k
  JOIN {{catalog}}.{{schema}}.promotions p USING (promo_id)
  JOIN {{catalog}}.{{schema}}.pos_weekly s
    ON s.retailer_id = k.retailer_id AND s.sku = k.sku
   AND s.week_start BETWEEN p.start_week AND DATE_ADD(p.end_week, 28)
  GROUP BY k.promo_id, k.sku
),
promoted_gross AS (
  SELECT promo_id, SUM(gross_sales_gbp) AS gross
  FROM {{catalog}}.{{schema}}.sell_in_weekly
  WHERE promo_id IS NOT NULL
  GROUP BY promo_id
)
SELECT p.promo_id, p.retailer_id, p.brand_id, b.category_id, p.start_week,
       SUM(x.promo_units) AS promo_units,
       SUM(x.base_units) AS baseline_units,
       SUM(x.incr) AS incremental_units,
       SUM(x.dip) AS post_promo_dip_units,
       SUM(x.incr) - SUM(x.dip) AS net_incremental_units,
       ROUND(ANY_VALUE(g.gross), 2) AS promoted_gross_sales_gbp,
       ROUND(ANY_VALUE(g.gross) * ANY_VALUE(p.agreed_funding_pct) / 100, 2) AS funding_gbp,
       ROUND(SUM((x.incr - x.dip) * (pr.list_price_gbp - pr.cogs_gbp)), 2) AS incremental_gross_profit_gbp
FROM per_sku x
JOIN {{catalog}}.{{schema}}.promotions p USING (promo_id)
JOIN {{catalog}}.{{schema}}.products pr USING (sku)
JOIN {{catalog}}.{{schema}}.brands b ON b.brand_id = p.brand_id
JOIN promoted_gross g USING (promo_id)
GROUP BY p.promo_id, p.retailer_id, p.brand_id, b.category_id, p.start_week
