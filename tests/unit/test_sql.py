from unittest.mock import MagicMock

import pytest
from databricks.sdk.service.sql import (
    ExecuteStatementRequestOnWaitTimeout,
    ResultData,
    ServiceError,
    StatementResponse,
    StatementState,
    StatementStatus,
)

from abx.sql import SqlError, render_sql, run_script, run_statement, split_statements


def _resp(state, rows=None, next_chunk=None, error=None):
    return StatementResponse(
        statement_id="st-1",
        status=StatementStatus(state=state, error=ServiceError(message=error) if error else None),
        result=ResultData(data_array=rows, next_chunk_index=next_chunk)
        if rows is not None
        else None,
    )


def test_run_statement_typed_params_and_rows():
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = _resp(
        StatementState.SUCCEEDED, [["a", "1"], ["b", None]]
    )
    rows = run_statement(w, "wh", "SELECT 1", {"s": "x", "i": 3, "f": 0.5, "b": True})
    assert rows == [["a", "1"], ["b", None]]
    kwargs = w.statement_execution.execute_statement.call_args.kwargs
    assert kwargs["on_wait_timeout"] == ExecuteStatementRequestOnWaitTimeout.CONTINUE
    params = {p.name: (p.value, p.type) for p in kwargs["parameters"]}
    assert params == {
        "s": ("x", None),
        "i": ("3", "INT"),
        "f": ("0.5", "DOUBLE"),
        "b": ("true", "BOOLEAN"),
    }


def test_run_statement_no_params_sends_none():
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = _resp(StatementState.SUCCEEDED, [])
    assert run_statement(w, "wh", "CREATE SCHEMA x") == []
    assert w.statement_execution.execute_statement.call_args.kwargs["parameters"] is None


def test_run_statement_polls_past_wait_timeout():
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = _resp(StatementState.RUNNING)
    w.statement_execution.get_statement.side_effect = [
        _resp(StatementState.RUNNING),
        _resp(StatementState.SUCCEEDED, [["done"]]),
    ]
    rows = run_statement(w, "wh", "CTAS", sleep=lambda _: None, clock=lambda: 0.0)
    assert rows == [["done"]]
    assert w.statement_execution.get_statement.call_count == 2


def test_run_statement_reads_all_chunks():
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = _resp(
        StatementState.SUCCEEDED, [["1"]], next_chunk=1
    )
    w.statement_execution.get_statement_result_chunk_n.return_value = ResultData(
        data_array=[["2"], ["3"]], next_chunk_index=None
    )
    assert run_statement(w, "wh", "SELECT") == [["1"], ["2"], ["3"]]


@pytest.mark.parametrize("state", [StatementState.FAILED, StatementState.CANCELED])
def test_run_statement_failure_raises(state):
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = _resp(state, error="no such table")
    with pytest.raises(SqlError, match="no such table"):
        run_statement(w, "wh", "SELECT")


def test_run_statement_failure_while_polling():
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = _resp(StatementState.PENDING)
    w.statement_execution.get_statement.return_value = _resp(StatementState.FAILED, error="quota")
    with pytest.raises(SqlError, match="quota"):
        run_statement(w, "wh", "SELECT", sleep=lambda _: None, clock=lambda: 0.0)


def test_run_statement_timeout_is_sql_error():
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = _resp(StatementState.PENDING)
    w.statement_execution.get_statement.return_value = _resp(StatementState.RUNNING)
    ticks = iter([0.0, 0.0, 1000.0])
    with pytest.raises(SqlError, match="not done after"):
        run_statement(
            w, "wh", "SELECT", timeout_s=10, sleep=lambda _: None, clock=lambda: next(ticks)
        )


def test_run_script_runs_in_order():
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = _resp(StatementState.SUCCEEDED, [])
    run_script(w, "wh", ["A", "B"])
    sent = [c.kwargs["statement"] for c in w.statement_execution.execute_statement.call_args_list]
    assert sent == ["A", "B"]


def test_render_sql_replaces_and_keeps_json_braces():
    tpl = 'SELECT ai_extract(x, \'{"type": "object"}\') FROM {{catalog}}.{{ schema }}.t'
    assert render_sql(tpl, {"catalog": "c", "schema": "s"}) == (
        'SELECT ai_extract(x, \'{"type": "object"}\') FROM c.s.t'
    )


def test_render_sql_unknown_placeholder_raises():
    with pytest.raises(KeyError, match="warehouse"):
        render_sql("{{catalog}} {{warehouse}}", {"catalog": "c"})


def test_split_statements_respects_quotes_bodies_and_comments():
    script = """
    -- leading comment; not a split
    CREATE TABLE a (x STRING COMMENT 'one; two');
    /* block ; comment */
    CREATE FUNCTION f() RETURNS STRING LANGUAGE PYTHON AS $$
    return "a;b"
    $$;
    SELECT `weird;name` FROM a;
    -- only a comment;
    """
    stmts = split_statements(script)
    assert len(stmts) == 3
    assert stmts[0].endswith("COMMENT 'one; two')")
    assert 'return "a;b"' in stmts[1]
    assert stmts[2].startswith("SELECT `weird;name`")


def test_split_statements_escaped_quote():
    assert split_statements(r"SELECT 'it\'s; fine'; SELECT 2") == [
        r"SELECT 'it\'s; fine'",
        "SELECT 2",
    ]
