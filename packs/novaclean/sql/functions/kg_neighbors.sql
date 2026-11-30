CREATE OR REPLACE FUNCTION {{catalog}}.{{schema}}.kg_neighbors(
  node STRING COMMENT 'A node id such as deduction:DD-MAXI-00111, promotion:PR-MAXI-PUREWASH-2026-27 or retailer:MAXI'
)
RETURNS TABLE (
  direction STRING, rel STRING, node_id STRING, node_type STRING, label STRING, inferred BOOLEAN
)
COMMENT 'Everything directly connected to one node of the NovaClean knowledge graph, in both directions, with the relationship and whether it was inferred by a rule.'
RETURN
  SELECT 'out' AS direction, e.rel, e.dst_id AS node_id, n.node_type, n.label, e.inferred
  FROM {{catalog}}.{{schema}}.kg_edges e
  JOIN {{catalog}}.{{schema}}.kg_nodes n ON n.node_id = e.dst_id
  WHERE e.src_id = trim(node)
  UNION ALL
  SELECT 'in' AS direction, e.rel, e.src_id AS node_id, n.node_type, n.label, e.inferred
  FROM {{catalog}}.{{schema}}.kg_edges e
  JOIN {{catalog}}.{{schema}}.kg_nodes n ON n.node_id = e.src_id
  WHERE e.dst_id = trim(node)
