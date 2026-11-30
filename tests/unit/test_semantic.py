"""Ontology -> SQL compiler (golden strings) and the thin runner (mocked warehouse)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml
from databricks.sdk.service.sql import (
    EndpointInfo,
    ResultData,
    StatementResponse,
    StatementState,
    StatementStatus,
)

from abx.semantic import apply as sa
from abx.semantic import compile as sc
from abx.semantic.ontology import load_ontology

ROOT = Path(__file__).resolve().parents[2] / "packs" / "novaclean"
NAMES = sc.Names("abx_demo", "novaclean")


@pytest.fixture(scope="module")
def ont():
    return load_ontology(ROOT / "ontology.yaml")


def test_create_table_has_comments_not_null_keys_and_rely_pk(ont):
    sql = sc.create_table(ont.entities["dc_closure"], NAMES)
    assert sql.startswith("CREATE OR REPLACE TABLE `abx_demo`.`novaclean`.`dc_closures` (")
    assert "closure_id STRING NOT NULL COMMENT 'Closure code.'" in sql
    assert "dc_id STRING COMMENT" in sql
    assert "CONSTRAINT pk_dc_closures PRIMARY KEY (closure_id) RELY" in sql
    assert sql.endswith(
        "COMMENT 'Closures of retailer DCs that the retailer notified to NovaClean.'"
    )


def test_sql_strings_are_escaped():
    assert sc.sql_str("it's a \\ test") == "'it\\'s a \\\\ test'"


def test_insert_from_csv_uses_explicit_schema(ont):
    sql = sc.insert_from_csv(ont.entities["brand"], NAMES, "/Volumes/c/s/raw/tables/brands.csv")
    assert "INSERT INTO `abx_demo`.`novaclean`.`brands` BY NAME" in sql
    assert "schema => 'brand_id STRING, brand_name STRING, category_id STRING'" in sql
    assert "mode => 'FAILFAST'" in sql


def test_tags_mark_data_class_domain_and_column_exceptions(ont):
    stmts = sc.tag_statements(ont.entities["product"], NAMES)
    assert "'data_class' = 'internal'" in stmts[0] and "'business_domain' = 'reference'" in stmts[0]
    assert any("ALTER COLUMN cogs_gbp SET TAGS ('data_class' = 'confidential')" in s for s in stmts)


def test_foreign_keys_reference_primary_keys(ont):
    fks = sc.foreign_key_statements(ont, NAMES)
    assert (
        "ALTER TABLE `abx_demo`.`novaclean`.`deductions` ADD CONSTRAINT fk_deductions_promo_id "
        "FOREIGN KEY (promo_id) REFERENCES `abx_demo`.`novaclean`.`promotions` (promo_id)"
    ) in fks
    assert sc.drop_foreign_keys([("t", "fk_a")], NAMES) == [
        "ALTER TABLE `abx_demo`.`novaclean`.`t` DROP CONSTRAINT IF EXISTS fk_a"
    ]


def test_metric_view_yaml_is_qualified_and_formatted(ont):
    stmt = sc.metric_view_statement("gtn_metrics", ont.metric_views["gtn_metrics"], NAMES)
    assert stmt.startswith(
        "CREATE OR REPLACE VIEW `abx_demo`.`novaclean`.`gtn_metrics`\nWITH METRICS"
    )
    body = yaml.safe_load(stmt.split("AS $$\n", 1)[1].rsplit("$$", 1)[0])
    assert body["version"] == "1.1"
    assert body["source"] == "abx_demo.novaclean.gtn_lines"
    assert body["joins"][0]["on"] == "source.retailer_id = dim_retailer.retailer_id"
    gross = next(m for m in body["measures"] if m["name"] == "Gross Sales")
    assert gross["format"] == {
        "type": "currency",
        "currency_code": "GBP",
        "decimal_places": {"type": "max", "places": 0},
    }
    rate = next(m for m in body["measures"] if m["name"] == "Net Revenue Realisation")
    assert rate["format"]["type"] == "percentage"
    assert len(sc.metric_view_statements(ont, NAMES)) == len(ont.metric_views)


def test_derived_queries_render_every_placeholder():
    queries = sa.derived_queries(ROOT / "sql" / "derived", NAMES)
    assert list(queries) == ["gtn_lines", "promo_results", "plan_vs_actual"]
    assert all("{{" not in q for q in queries.values())
    assert "abx_demo.novaclean.trade_accruals" in queries["gtn_lines"]


def _ok(rows=None):
    return StatementResponse(
        statement_id="s",
        status=StatementStatus(state=StatementState.SUCCEEDED),
        result=ResultData(data_array=rows or []),
    )


def test_resolve_warehouse_by_id_or_name(settings):
    w = MagicMock()
    assert sa.resolve_warehouse(w, settings.model_copy(update={"sql_warehouse_id": "x"})) == "x"
    w.warehouses.list.return_value = [
        EndpointInfo(id="1", name="other"),
        EndpointInfo(id="2", name="abx-demo"),
    ]
    assert sa.resolve_warehouse(w, settings) == "2"
    w.warehouses.list.return_value = []
    with pytest.raises(sa.WarehouseNotFoundError):
        sa.resolve_warehouse(w, settings)


def test_load_base_tables_drops_fks_then_creates_and_fills(ont):
    w = MagicMock()
    w.statement_execution.execute_statement.side_effect = lambda **kw: (
        _ok([["deductions", "fk_old"]]) if "information_schema" in kw["statement"] else _ok()
    )
    paths = {t: f"/Volumes/x/{t}.csv" for t in ont.tables("base")}
    sa.load_base_tables(w, "wh", ont, NAMES, paths)
    sent = [c.kwargs["statement"] for c in w.statement_execution.execute_statement.call_args_list]
    assert "DROP CONSTRAINT IF EXISTS fk_old" in sent[1]
    creates = [s for s in sent if s.startswith("CREATE OR REPLACE TABLE")]
    inserts = [s for s in sent if s.startswith("INSERT INTO")]
    assert len(creates) == len(inserts) == len(ont.tables("base"))


def test_apply_semantics_skips_missing_tables(ont):
    present = set(ont.tables("base", "derived"))
    w = MagicMock()

    def respond(**kw):
        stmt = kw["statement"]
        if "information_schema.tables" in stmt:
            return _ok([[t] for t in sorted(present)])
        return _ok()

    w.statement_execution.execute_statement.side_effect = respond
    counts = sa.apply_semantics(w, "wh", ont, NAMES)
    assert counts["metric_views"] == len(ont.metric_views)
    assert counts["foreign_keys"] == sum(
        1
        for e in ont.entities.values()
        for fk in e.foreign_keys
        if e.table in present and ont.entities[fk.references].table in present
    )
    sent = " ".join(
        c.kwargs["statement"] for c in w.statement_execution.execute_statement.call_args_list
    )
    assert "`agreement_terms` SET TAGS" not in sent


def test_upload_tables_writes_csvs(settings):
    w = MagicMock()
    paths = sa.upload_tables(w, settings, {"brands": b"a\n"})
    assert paths == {"brands": f"{settings.volume_path}/tables/brands.csv"}
    w.files.upload.assert_called_once()


def test_create_functions_renders_each_file(tmp_path):
    (tmp_path / "f.sql").write_text(
        "CREATE OR REPLACE FUNCTION {{catalog}}.{{schema}}.f() RETURNS INT RETURN 1"
    )
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = _ok()
    assert sa.create_functions(w, "wh", NAMES, tmp_path) == ["f"]
    sent = w.statement_execution.execute_statement.call_args.kwargs["statement"]
    assert sent.startswith("CREATE OR REPLACE FUNCTION abx_demo.novaclean.f()")


def test_repo_function_and_kg_sql_render():
    for folder in ("kg", "functions"):
        for path in (ROOT / "sql" / folder).glob("*.sql"):
            from abx.sql import render_sql

            assert "{{" not in render_sql(path.read_text(), {"catalog": "c", "schema": "s"})
