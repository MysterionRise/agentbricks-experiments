"""PDF rendering, extraction SQL and the extraction accuracy gate, all offline."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml
from databricks.sdk.service.sql import (
    ResultData,
    StatementResponse,
    StatementState,
    StatementStatus,
)

from abx.extract import run as xr
from abx.extract import spec as xs
from abx.gen.pdf import render_pdf
from abx.gen.world import GeneratedDoc
from abx.semantic.compile import Names

ROOT = Path(__file__).resolve().parents[2] / "packs" / "novaclean"
NAMES = Names("abx_demo", "novaclean")


@pytest.fixture(scope="module")
def spec() -> xs.ExtractionSpec:
    return xs.ExtractionSpec.model_validate(yaml.safe_load((ROOT / "extraction.yaml").read_text()))


@pytest.fixture(scope="module")
def truth() -> dict:
    return json.loads((ROOT / "ground_truth.json").read_text())["documents"]


def test_every_doc_type_has_a_spec_and_target_table(spec, truth, repo_root):
    from abx.semantic.ontology import load_ontology

    ont = load_ontology(ROOT / "ontology.yaml")
    assert {t["doc_type"] for t in truth.values()} == set(spec.documents)
    for doc in spec.documents.values():
        entity = ont.by_table()[doc.table]
        assert set(doc.fields) | {"source_path"} == set(entity.columns), doc.table
        assert doc.key in entity.primary_key


@pytest.mark.parametrize("doc_type", ["trade_agreement", "deal_sheet", "deduction_notice"])
def test_pdfs_render_stably_with_every_field(doc_type, truth):
    doc_id, fields = next((k, v) for k, v in truth.items() if v["doc_type"] == doc_type)
    doc = GeneratedDoc(
        doc_type,
        doc_id,
        fields["path"],
        {k: v for k, v in fields.items() if k not in {"doc_type", "path"}},
    )
    a, b = render_pdf(doc), render_pdf(doc)
    assert a.startswith(b"%PDF") and a == b


def test_unknown_doc_type_raises():
    with pytest.raises(ValueError, match="no PDF template"):
        render_pdf(GeneratedDoc("invoice", "x", "x.pdf", {}))


def test_sql_is_incremental_and_typed(spec):
    parse = xs.parse_sql(spec, NAMES, "/Volumes/abx_demo/novaclean/raw/docs")
    assert "ai_parse_document(content, map('version', '2.0'))" in parse
    assert "NOT IN (SELECT source_path FROM `abx_demo`.`novaclean`.`doc_parsed`)" in parse
    assert "WHEN path LIKE '%/notices/%' THEN 'deduction_notice'" in parse
    doc = spec.documents["deal_sheet"]
    extract = xs.extract_sql("deal_sheet", doc, NAMES)
    assert "ai_extract(text, " in extract and "'version', '2.1'" in extract
    schema = json.loads(xs.json_schema(doc))
    assert schema["start_date"]["type"] == "string"  # dates asked as text, cast later
    typed = xs.typed_query("deal_sheet", doc, NAMES)
    assert (
        "try_cast(coalesce(response:start_date:value::STRING, response:start_date::STRING) AS DATE)"
        in typed
    )
    assert "regexp_extract(source_path" in typed


@pytest.mark.parametrize(
    ("ftype", "match", "expected", "got", "ok"),
    [
        ("number", "exact", 24.0, "24", True),
        ("number", "exact", 24.0, {"value": 24}, True),
        ("number", "exact", 24.0, "24%", True),
        ("number", "exact", 360771.57, "GBP 360,771.57", True),
        ("number", "exact", 24.0, "25", False),
        ("integer", "exact", 90, 90.0, True),
        ("date", "exact", "2026-07-06", "2026-07-06T00:00:00", True),
        ("date", "exact", "2026-07-06", "6 July 2026", False),
        ("string", "exact", "MaxiMart", " maximart ", True),
        ("string", "exact", None, None, True),
        ("string", "exact", None, "Northgate DC", False),
        (
            "string",
            "text",
            "No OTIF charge applies to a delivery affected by a closure",
            "No OTIF charge applies to a delivery affected by a closure.",
            True,
        ),
        (
            "string",
            "text",
            "No OTIF charge applies to a delivery affected by a closure",
            "Payment within 45 days",
            False,
        ),
    ],
)
def test_field_matching(ftype, match, expected, got, ok):
    f = xs.FieldSpec(type=ftype, description="d", match=match)
    assert xs.field_matches(f, expected, got) is ok


def test_score_counts_missing_documents_and_fields(spec, truth):
    perfect = dict(truth)
    s = xs.score(spec, truth, perfect)
    assert s.field_accuracy == 1.0 and s.doc_coverage == 1.0
    t = xs.ExtractionThresholds(min_field_accuracy=0.95, min_doc_coverage=1.0)
    assert xs.apply_extraction_gate(s, t) == []
    some_id = next(iter(truth))
    broken = dict(perfect)
    del broken[some_id]
    s = xs.score(spec, truth, broken)
    assert s.missing_docs == [some_id] and s.doc_coverage < 1.0
    reasons = xs.apply_extraction_gate(s, t)
    assert any("without an extraction" in r for r in reasons)


def test_fetch_responses_keys_by_file_stem():
    w = MagicMock()
    w.statement_execution.execute_statement.return_value = StatementResponse(
        statement_id="s",
        status=StatementStatus(state=StatementState.SUCCEEDED),
        result=ResultData(
            data_array=[["/Volumes/x/docs/notices/DD-MAXI-00111.pdf", '{"claimed_rate_pct": 30}']]
        ),
    )
    assert xr.fetch_responses(w, "wh", NAMES) == {"DD-MAXI-00111": {"claimed_rate_pct": 30}}


def test_upload_docs_renders_into_folders(settings, truth):
    doc_id, fields = next((k, v) for k, v in truth.items() if v["doc_type"] == "trade_agreement")
    doc = GeneratedDoc(
        "trade_agreement",
        doc_id,
        fields["path"],
        {k: v for k, v in fields.items() if k not in {"doc_type", "path"}},
    )
    w = MagicMock()
    assert xr.upload_docs(w, settings, [doc]) == 1
    w.files.create_directory.assert_called_once_with(f"{settings.volume_path}/docs/agreements")
    assert w.files.upload.call_args.args[0] == f"{settings.volume_path}/docs/{fields['path']}"
