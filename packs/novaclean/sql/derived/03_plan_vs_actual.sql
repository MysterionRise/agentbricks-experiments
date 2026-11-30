-- Actual gross-to-net per retailer, category and fiscal quarter, next to the
-- commercial plan pro-rated by the weeks of the quarter that have data
-- (so the part-quarter at the end of the data compares fairly).
WITH actual AS (
  SELECT g.retailer_id, g.category_id, w.fiscal_year, w.fiscal_quarter,
         COUNT(DISTINCT g.week_start) AS weeks,
         SUM(CASE WHEN g.line = 'GROSS_SALES' THEN g.amount_gbp ELSE 0 END) AS actual_gross_sales_gbp,
         SUM(g.amount_gbp) AS actual_net_revenue_gbp
  FROM {{catalog}}.{{schema}}.gtn_lines g
  JOIN {{catalog}}.{{schema}}.calendar_weeks w USING (week_start)
  GROUP BY ALL
)
SELECT a.retailer_id, a.category_id, a.fiscal_year, a.fiscal_quarter,
       ROUND(a.actual_gross_sales_gbp, 2) AS actual_gross_sales_gbp,
       ROUND(a.actual_net_revenue_gbp, 2) AS actual_net_revenue_gbp,
       ROUND(p.planned_gross_sales_gbp * a.weeks / 52, 2) AS planned_gross_sales_gbp,
       ROUND(p.planned_net_revenue_gbp * a.weeks / 52, 2) AS planned_net_revenue_gbp
FROM actual a
JOIN {{catalog}}.{{schema}}.commercial_plan p
  ON p.retailer_id = a.retailer_id AND p.category_id = a.category_id
 AND p.fiscal_year = a.fiscal_year
