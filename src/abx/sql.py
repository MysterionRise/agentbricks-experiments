"""Thin SQL execution over a warehouse, plus pure helpers for SQL text.

Everything that runs DDL, CTAS, ``ai_extract`` or a system-table query goes
through ``run_statement``. It waits past the Statement Execution API's 50-second
synchronous limit by polling, because CTAS and AI Functions over hundreds of
documents take minutes, and a statement still RUNNING is not an error.

SQL templates use ``{{name}}`` placeholders, not ``str.format`` braces, so JSON
schemas inside ``ai_extract`` calls need no escaping. ``render_sql`` refuses
unknown placeholders rather than leaving them in the statement.
"""

from __future__ import annotations

import logging
import re
import time
from typing import TYPE_CHECKING

from databricks.sdk.service.sql import (
    ExecuteStatementRequestOnWaitTimeout,
    StatementParameterListItem,
    StatementState,
)

from abx.poll import PollError, PollTimeoutError, poll_until

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from databricks.sdk import WorkspaceClient
    from databricks.sdk.service.sql import StatementResponse

log = logging.getLogger(__name__)

Param = str | int | float
Row = list[str | None]

_TERMINAL_BAD = {StatementState.FAILED, StatementState.CANCELED, StatementState.CLOSED}
_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


class SqlError(RuntimeError):
    """A statement did not succeed."""


def _param(name: str, value: Param) -> StatementParameterListItem:
    # bool is an int subclass; send it as the SQL literal Databricks expects.
    if isinstance(value, bool):
        return StatementParameterListItem(name=name, value=str(value).lower(), type="BOOLEAN")
    if isinstance(value, int):
        return StatementParameterListItem(name=name, value=str(value), type="INT")
    if isinstance(value, float):
        return StatementParameterListItem(name=name, value=repr(value), type="DOUBLE")
    return StatementParameterListItem(name=name, value=value)


def _state(response: StatementResponse) -> StatementState | None:
    return response.status.state if response.status else None


def _error(response: StatementResponse) -> str:
    status = response.status
    detail = status.error.message if status and status.error else "unknown error"
    return f"statement {response.statement_id} state={_state(response)}: {detail}"


def _rows(w: WorkspaceClient, response: StatementResponse) -> list[Row]:
    result = response.result
    rows: list[Row] = [list(r) for r in (result.data_array or [])] if result else []
    next_chunk = result.next_chunk_index if result else None
    while next_chunk is not None and response.statement_id:
        chunk = w.statement_execution.get_statement_result_chunk_n(
            response.statement_id, next_chunk
        )
        rows.extend(list(r) for r in (chunk.data_array or []))
        next_chunk = chunk.next_chunk_index
    return rows


def run_statement(
    w: WorkspaceClient,
    warehouse_id: str,
    sql: str,
    params: Mapping[str, Param] | None = None,
    *,
    timeout_s: float = 900,
    poll_s: float = 3,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> list[Row]:
    """Execute one statement and return all rows as strings (or None).

    Raises ``SqlError`` on FAILED, CANCELED or CLOSED, and on timeout.
    """
    response = w.statement_execution.execute_statement(
        statement=sql,
        warehouse_id=warehouse_id,
        parameters=[_param(k, v) for k, v in (params or {}).items()] or None,
        wait_timeout="50s",
        on_wait_timeout=ExecuteStatementRequestOnWaitTimeout.CONTINUE,
    )
    if _state(response) in _TERMINAL_BAD or response.status is None:
        raise SqlError(_error(response))
    if _state(response) != StatementState.SUCCEEDED:
        statement_id = response.statement_id or ""
        try:
            response = poll_until(
                lambda: w.statement_execution.get_statement(statement_id),
                done=lambda r: _state(r) == StatementState.SUCCEEDED,
                failed=lambda r: _error(r) if _state(r) in _TERMINAL_BAD else None,
                describe=lambda r: str(_state(r)),
                what=f"statement {statement_id}",
                timeout_s=timeout_s,
                poll_s=poll_s,
                sleep=sleep,
                clock=clock,
            )
        except (PollError, PollTimeoutError) as exc:
            raise SqlError(str(exc)) from exc
    return _rows(w, response)


def run_script(
    w: WorkspaceClient,
    warehouse_id: str,
    statements: list[str],
    *,
    timeout_s: float = 900,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Run statements in order; the first failure stops the script."""
    for i, stmt in enumerate(statements, 1):
        log.info("sql %d/%d: %s", i, len(statements), stmt.strip().splitlines()[0][:100])
        run_statement(w, warehouse_id, stmt, timeout_s=timeout_s, sleep=sleep)


def first_row(rows: list[Row]) -> Row:
    """The first row, or an empty list."""
    return rows[0] if rows else []


def render_sql(template: str, names: Mapping[str, str]) -> str:
    """Replace ``{{name}}`` placeholders; unknown names raise ``KeyError``."""
    missing = sorted({m.group(1) for m in _PLACEHOLDER.finditer(template)} - set(names))
    if missing:
        msg = f"SQL template uses undefined placeholders: {', '.join(missing)}"
        raise KeyError(msg)
    return _PLACEHOLDER.sub(lambda m: names[m.group(1)], template)


def split_statements(text: str) -> list[str]:
    """Split a SQL script on top-level semicolons.

    Semicolons inside quotes, backticks, ``$$`` bodies (SQL/Python UDFs) and
    comments do not split. Empty statements are dropped.
    """
    out: list[str] = []
    buf: list[str] = []
    i, n = 0, len(text)
    quote: str | None = None
    while i < n:
        ch = text[i]
        two = text[i : i + 2]
        if quote is not None:
            buf.append(ch)
            if quote == "$$" and two == "$$":
                buf.append("$")
                i += 2
                quote = None
                continue
            if quote in {"'", '"', "`"} and ch == quote:
                quote = None
            elif quote in {"'", '"'} and ch == "\\" and i + 1 < n:
                buf.append(text[i + 1])
                i += 1
            i += 1
            continue
        if two == "--":
            end = text.find("\n", i)
            end = n if end == -1 else end
            buf.append(text[i:end])
            i = end
            continue
        if two == "/*":
            end = text.find("*/", i + 2)
            end = n if end == -1 else end + 2
            buf.append(text[i:end])
            i = end
            continue
        if two == "$$":
            quote = "$$"
            buf.append(two)
            i += 2
            continue
        if ch in {"'", '"', "`"}:
            quote = ch
        if ch == ";":
            stmt = "".join(buf).strip()
            if _has_code(stmt):
                out.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    stmt = "".join(buf).strip()
    if _has_code(stmt):
        out.append(stmt)
    return out


def _has_code(stmt: str) -> bool:
    """True when the statement is more than comments and whitespace."""
    without = re.sub(r"/\*.*?\*/", "", stmt, flags=re.DOTALL)
    without = re.sub(r"--[^\n]*", "", without)
    return bool(without.strip())
