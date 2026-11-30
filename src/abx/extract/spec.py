"""Extraction spec, SQL and scoring: PDFs to governed tables, measured.

Pure. ``parse_sql`` and ``extract_sql`` are incremental: they only touch files
not yet parsed or extracted, so re-running costs nothing for unchanged
documents. ``typed_query`` builds the SELECT that fills a target table from the
raw responses. ``score`` compares raw responses with the ground truth, field by
field, because the PDFs were rendered from known records: extraction accuracy is
a measurement, not an opinion.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from abx.semantic.compile import Names, sql_str

FieldType = Literal["string", "number", "integer", "date"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldSpec(_Strict):
    """One field to extract."""

    type: FieldType
    description: str
    match: Literal["exact", "text"] = "exact"


class DocSpec(_Strict):
    """One kind of document."""

    folder: str
    table: str
    key: str
    instructions: str
    fields: dict[str, FieldSpec]


class ExtractionSpec(_Strict):
    """``extraction.yaml``."""

    documents: dict[str, DocSpec] = Field(default_factory=dict)


_SQL_CAST = {"string": "STRING", "number": "DOUBLE", "integer": "INT", "date": "DATE"}


def json_schema(doc: DocSpec) -> str:
    """The ai_extract schema: dates are asked for as strings and cast afterwards."""
    schema = {
        name: {"type": "string" if f.type == "date" else f.type, "description": f.description}
        for name, f in doc.fields.items()
    }
    return json.dumps(schema, separators=(",", ":"))


def parse_sql(spec: ExtractionSpec, names: Names, docs_root: str) -> str:
    """Parse PDFs not yet in doc_parsed (any document type)."""
    cases = " ".join(
        f"WHEN path LIKE {sql_str(f'%/{d.folder}/%')} THEN {sql_str(t)}"
        for t, d in spec.documents.items()
    )
    # Identifiers come from the pack's spec and values are quoted with sql_str.
    return (
        f"INSERT INTO {names.fqn('doc_parsed')} BY NAME\n"  # nosec B608 - spec identifiers
        "SELECT path AS source_path,\n"
        f"       CASE {cases} END AS doc_type,\n"
        "       parsed,\n"
        "       concat_ws('\\n', transform(\n"
        "         try_variant_get(parsed, '$.document.elements', 'ARRAY<VARIANT>'),\n"
        "         e -> variant_get(e, '$.content', 'STRING'))) AS text,\n"
        "       current_timestamp() AS parsed_at\n"
        "FROM (\n"
        "  SELECT path, ai_parse_document(content, map('version', '2.0')) AS parsed\n"
        f"  FROM read_files({sql_str(docs_root)}, format => 'binaryFile',\n"
        "                  recursiveFileLookup => true, pathGlobFilter => '*.pdf')\n"
        f"  WHERE path NOT IN (SELECT source_path FROM {names.fqn('doc_parsed')})\n"
        ")"
    )


def extract_sql(doc_type: str, doc: DocSpec, names: Names) -> str:
    """Extract fields from parsed documents of one type not yet extracted."""
    options = f"map('version', '2.1', 'instructions', {sql_str(doc.instructions)})"
    schema = sql_str(json_schema(doc))
    return (
        f"INSERT INTO {names.fqn('doc_extractions')} BY NAME\n"  # nosec B608 - spec identifiers
        "SELECT source_path, doc_type,\n"
        "       r:response AS response,\n"
        "       r:error_message::STRING AS error_message,\n"
        "       current_timestamp() AS extracted_at\n"
        "FROM (\n"
        f"  SELECT source_path, doc_type, ai_extract(text, {schema}, {options}) AS r\n"
        f"  FROM {names.fqn('doc_parsed')}\n"
        f"  WHERE doc_type = {sql_str(doc_type)} AND text IS NOT NULL\n"
        f"    AND source_path NOT IN (SELECT source_path FROM {names.fqn('doc_extractions')})\n"
        ")"
    )


def typed_query(doc_type: str, doc: DocSpec, names: Names) -> str:
    """SELECT for the target table from raw responses. The key falls back to the file
    name so a single miss cannot fail the primary key; the gate scores the raw value."""
    cols = []
    for name, f in doc.fields.items():
        # Version 2.1 wraps each field as {"value": ...}; 2.0 returns the scalar.
        raw = f"coalesce(response:{name}:value::STRING, response:{name}::STRING)"
        expr = f"try_cast({raw} AS {_SQL_CAST[f.type]})" if f.type != "string" else raw
        if name == doc.key:
            expr = f"coalesce({raw}, regexp_extract(source_path, '([^/]+)\\\\.pdf$', 1))"
        cols.append(f"       {expr} AS {name}")
    cols.append("       source_path")
    return (
        "SELECT\n" + ",\n".join(cols) + "\n"  # nosec B608 - spec identifiers
        f"FROM {names.fqn('doc_extractions')}\n"
        f"WHERE doc_type = {sql_str(doc_type)}\n"
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY "
        f"coalesce(response:{doc.key}:value::STRING, response:{doc.key}::STRING, source_path) "
        "ORDER BY extracted_at DESC) = 1"
    )


def latest_responses_sql(names: Names) -> str:
    """The newest raw response per document, as JSON text."""
    return (
        f"SELECT source_path, to_json(response) FROM {names.fqn('doc_extractions')} "  # nosec B608
        "QUALIFY ROW_NUMBER() OVER (PARTITION BY source_path ORDER BY extracted_at DESC) = 1"
    )


# ---------------------------------------------------------------- scoring

_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def normalize(ftype: FieldType, value: Any) -> Any:  # noqa: ANN401 - JSON scalars
    """Comparable form of a value; None for missing or unparseable."""
    if value is None or value == "":
        return None
    try:
        if ftype in {"number", "integer"}:
            text = str(value).replace(",", "").replace("GBP", "").replace("%", "").strip()
            return round(float(text), 4)
        if ftype == "date":
            return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return None
    return " ".join(str(value).split()).casefold()


def unwrap(value: Any) -> Any:  # noqa: ANN401 - JSON scalars
    """ai_extract 2.1 returns {"value": x, ...} per field; 2.0 returns x."""
    if isinstance(value, dict) and "value" in value:
        return value["value"]
    return value


def field_matches(f: FieldSpec, expected: Any, got: Any) -> bool:  # noqa: ANN401
    """True when the extracted value equals the truth (token overlap for text)."""
    e, g = normalize(f.type, expected), normalize(f.type, unwrap(got))
    if e is None:
        return g is None
    if g is None:
        return False
    if f.match == "text":
        te, tg = _tokens(str(e)), _tokens(str(g))
        return len(te & tg) / max(1, len(te | tg)) >= 0.8
    return bool(e == g)


@dataclass(frozen=True)
class ExtractionSummary:
    """Field-level accuracy over every document in the ground truth."""

    documents: int
    extracted: int
    fields: int
    correct: int
    per_field: dict[str, tuple[int, int]] = field(default_factory=dict)  # name -> (ok, total)
    missing_docs: list[str] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)  # (doc id, field)

    @property
    def field_accuracy(self) -> float:
        """Correct fields over all expected fields, missing documents included."""
        return self.correct / self.fields if self.fields else 0.0

    @property
    def doc_coverage(self) -> float:
        """Documents with an extraction over documents expected."""
        return self.extracted / self.documents if self.documents else 0.0

    def as_dict(self) -> dict[str, Any]:
        """JSON-friendly form for the report."""
        return {
            "documents": self.documents,
            "extracted": self.extracted,
            "field_accuracy": self.field_accuracy,
            "doc_coverage": self.doc_coverage,
            "per_field": {k: list(v) for k, v in sorted(self.per_field.items())},
            "missing_docs": self.missing_docs[:50],
            "errors": [list(e) for e in self.errors[:50]],
        }


def score(
    spec: ExtractionSpec,
    truth_docs: dict[str, dict[str, Any]],
    responses: dict[str, dict[str, Any]],
) -> ExtractionSummary:
    """Compare raw responses (keyed by file stem) with the ground truth documents."""
    fields = correct = extracted = 0
    per_field: dict[str, list[int]] = {}
    missing: list[str] = []
    errors: list[tuple[str, str]] = []
    for doc_id, truth in sorted(truth_docs.items()):
        doc = spec.documents.get(truth["doc_type"])
        if doc is None:
            continue
        got = responses.get(doc_id)
        if got is None:
            missing.append(doc_id)
        else:
            extracted += 1
        for name, f in doc.fields.items():
            key = f"{truth['doc_type']}.{name}"
            ok_total = per_field.setdefault(key, [0, 0])
            ok_total[1] += 1
            fields += 1
            if got is not None and field_matches(f, truth.get(name), got.get(name)):
                correct += 1
                ok_total[0] += 1
            else:
                errors.append((doc_id, name))
    return ExtractionSummary(
        documents=sum(1 for t in truth_docs.values() if t["doc_type"] in spec.documents),
        extracted=extracted,
        fields=fields,
        correct=correct,
        per_field={k: (v[0], v[1]) for k, v in per_field.items()},
        missing_docs=missing,
        errors=errors,
    )


class ExtractionThresholds(BaseModel):
    """``[tool.abx.gate.extraction]``."""

    model_config = ConfigDict(extra="forbid")

    min_field_accuracy: float = Field(ge=0, le=1)
    min_doc_coverage: float = Field(ge=0, le=1)


def apply_extraction_gate(summary: ExtractionSummary, t: ExtractionThresholds) -> list[str]:
    """Reasons the extraction gate fails; empty when it passes."""
    reasons = []
    if summary.doc_coverage < t.min_doc_coverage:
        reasons.append(
            f"{len(summary.missing_docs)} documents without an extraction "
            f"(coverage {summary.doc_coverage:.2f}, min {t.min_doc_coverage:.2f})"
        )
    if summary.field_accuracy < t.min_field_accuracy:
        worst = sorted(summary.per_field.items(), key=lambda kv: kv[1][0] / max(1, kv[1][1]))[:3]
        shown = ", ".join(f"{k} {ok}/{n}" for k, (ok, n) in worst)
        reasons.append(
            f"field accuracy {summary.field_accuracy:.3f} below {t.min_field_accuracy:.3f} "
            f"(worst: {shown})"
        )
    return reasons
