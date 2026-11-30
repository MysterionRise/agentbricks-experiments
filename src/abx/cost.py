"""Cost and usage of the serving endpoint from Databricks system tables.

Two queries through a SQL warehouse:

* ``system.serving.endpoint_usage`` joined to ``system.serving.served_entities``
  for request and token counts;
* ``system.billing.usage`` joined to ``system.billing.list_prices`` for DBU and
  list-price USD attributed to the endpoint.

Column names follow the system table reference. The first real run validates
them; until then ``CostSummary.available`` is False and the report says so
rather than printing zeros.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from abx.sql import SqlError, first_row, run_statement

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient

    from abx.config import Settings

log = logging.getLogger(__name__)

USAGE_SQL = """
SELECT
  COUNT(*)                                          AS requests,
  COALESCE(SUM(u.input_token_count), 0)             AS input_tokens,
  COALESCE(SUM(u.output_token_count), 0)            AS output_tokens,
  COALESCE(SUM(CASE WHEN u.status_code <> 200 THEN 1 ELSE 0 END), 0) AS failed_requests
FROM system.serving.endpoint_usage u
-- served_entities keeps one row per config version, so a join would count each
-- request once per version; filter on the set of ids instead.
WHERE u.served_entity_id IN (
    SELECT served_entity_id FROM system.serving.served_entities
    WHERE endpoint_name = :endpoint_name
  )
  -- A parameter marker cannot sit inside an INTERVAL literal.
  AND u.request_time >= CURRENT_TIMESTAMP() - make_dt_interval(:window_days)
"""

BILLING_SQL = """
SELECT
  COALESCE(SUM(b.usage_quantity), 0)                       AS dbu,
  COALESCE(SUM(b.usage_quantity * p.pricing.default), 0)   AS usd_list,
  COUNT(*)                                                 AS billing_rows
FROM system.billing.usage b
LEFT JOIN system.billing.list_prices p
  ON b.sku_name = p.sku_name
 AND b.cloud = p.cloud
 AND b.usage_start_time >= p.price_start_time
 AND (p.price_end_time IS NULL OR b.usage_start_time < p.price_end_time)
WHERE b.usage_metadata.endpoint_name = :endpoint_name
  AND b.usage_start_time >= CURRENT_TIMESTAMP() - make_dt_interval(:window_days)
"""


@dataclass(frozen=True)
class CostSummary:
    """Usage and cost over the window. ``available`` is False when queries failed."""

    endpoint_name: str
    window_days: int
    available: bool
    note: str = ""
    requests: int = 0
    failed_requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    dbu: float = 0.0
    usd_list: float = 0.0

    @property
    def usd_per_1k_requests(self) -> float | None:
        """List-price cost per thousand requests, or None without traffic."""
        if not self.available or self.requests == 0:
            return None
        return self.usd_list / self.requests * 1000

    def as_dict(self) -> dict[str, Any]:
        """JSON-friendly form."""
        return {
            "endpoint_name": self.endpoint_name,
            "window_days": self.window_days,
            "available": self.available,
            "note": self.note,
            "requests": self.requests,
            "failed_requests": self.failed_requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "dbu": self.dbu,
            "usd_list": self.usd_list,
            "usd_per_1k_requests": self.usd_per_1k_requests,
        }


# Kept for callers that caught the old name; every query error is now a SqlError.
CostQueryError = SqlError


def _run_query(
    w: WorkspaceClient, warehouse_id: str, sql: str, endpoint_name: str, window_days: int
) -> list[Any]:
    """Execute one parameterised statement and return the first row's values."""
    rows = run_statement(
        w, warehouse_id, sql, {"endpoint_name": endpoint_name, "window_days": window_days}
    )
    return list(first_row(rows))


def _int(value: object) -> int:
    # The Statement Execution API returns every value as a string, e.g. "12" or "12.0".
    return int(float(str(value))) if value is not None else 0


def _float(value: object) -> float:
    return float(str(value)) if value is not None else 0.0


def fetch_cost(w: WorkspaceClient, settings: Settings, endpoint_name: str) -> CostSummary:
    """Query both tables. Any failure yields an unavailable summary with the reason."""
    if not settings.sql_warehouse_id:
        return CostSummary(
            endpoint_name,
            settings.cost_window_days,
            available=False,
            note="ABX_SQL_WAREHOUSE_ID not set; system tables need a SQL warehouse",
        )
    try:
        usage = _run_query(
            w, settings.sql_warehouse_id, USAGE_SQL, endpoint_name, settings.cost_window_days
        )
        billing = _run_query(
            w, settings.sql_warehouse_id, BILLING_SQL, endpoint_name, settings.cost_window_days
        )
    except Exception as exc:
        log.warning("cost query failed: %s", exc)
        return CostSummary(endpoint_name, settings.cost_window_days, available=False, note=str(exc))

    requests, input_tokens, output_tokens, failed = (usage + [None] * 4)[:4]
    dbu, usd_list, billing_rows = (billing + [None] * 3)[:3]
    # COUNT and COALESCE always return a row, so "nothing found" shows up as zero.
    # Zero is not a measurement here: say why the number is missing instead.
    gaps: list[str] = []
    if _int(requests) == 0:
        gaps.append(
            f"no rows in system.serving.endpoint_usage for {endpoint_name} in the last "
            f"{settings.cost_window_days} days (agent endpoints may not record usage; ADR 0003)"
        )
    if _int(billing_rows) == 0:
        gaps.append(f"no billing rows attributed to {endpoint_name} in system.billing.usage")
    if gaps:
        return CostSummary(
            endpoint_name, settings.cost_window_days, available=False, note="; ".join(gaps)
        )
    return CostSummary(
        endpoint_name=endpoint_name,
        window_days=settings.cost_window_days,
        available=True,
        requests=_int(requests),
        failed_requests=_int(failed),
        input_tokens=_int(input_tokens),
        output_tokens=_int(output_tokens),
        dbu=_float(dbu),
        usd_list=_float(usd_list),
    )
