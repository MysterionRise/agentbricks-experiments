CREATE OR REPLACE FUNCTION {{catalog}}.{{schema}}.policy_search(
  question STRING COMMENT 'A question or keywords about NovaClean commercial policy'
)
RETURNS TABLE (doc_id STRING, title STRING, section STRING, text STRING, score DOUBLE)
COMMENT 'Search the NovaClean Commercial Policy Manual (trade terms, promotion rules, deduction SOP, OTIF programme, approval matrix, data classification, AI use, retailer playbooks). Returns the five most relevant passages with their document and section for citation.'
RETURN
  SELECT doc_id, title, section, text, search_score AS score
  FROM vector_search(
    index => '{{index}}',
    query_text => question,
    query_type => 'HYBRID',
    num_results => 5
  )
