"""Compile an authored Genie Agent (YAML) plus the ontology into ``serialized_space``.

Pure. The result follows the Genie Agents API (version 2):

* every id is a stable 32-character hex string derived from its content key, so
  recompiling an unchanged spec yields an identical payload and ``genie diff``
  shows nothing;
* every id-keyed array is sorted by id, sources by identifier, column configs
  by column name;
* column descriptions and synonyms come from the ontology, and entity matching
  is turned on only where the spec asks for it.

Benchmarks are compiled into ``benchmarks.questions`` only. They never become
example SQL; that separation is what keeps them a held-out test.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

from abx.sql import render_sql

if TYPE_CHECKING:
    from abx.semantic.compile import Names
    from abx.semantic.ontology import Ontology

SPACE_VERSION = 2


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExampleSql(_Strict):
    """A worked example: teaches Genie a query shape."""

    question: str
    sql: str
    usage_guidance: str | None = None


class AuthoredSpace(_Strict):
    """``genie/<space>.yaml`` as written by a person."""

    title: str
    description: str
    parent_path: str
    metric_views: list[str] = Field(default_factory=list)
    tables: list[str] = Field(default_factory=list)
    entity_matching: dict[str, list[str]] = Field(default_factory=dict)
    text_instruction: str
    sample_questions: list[str] = Field(default_factory=list)
    example_sqls: list[ExampleSql] = Field(default_factory=list)
    sql_functions: list[str] = Field(default_factory=list)


class BenchmarkQuestion(_Strict):
    """A held-out question with its canonical SQL answer."""

    id: str
    question: str
    sql: str
    evaluation_note: str | None = None


class Benchmarks(_Strict):
    """``genie/benchmarks.yaml``."""

    questions: list[BenchmarkQuestion]


@dataclass(frozen=True)
class CompiledSpace:
    """What ``create_space`` / ``update_space`` need."""

    title: str
    description: str
    parent_path: str
    space: dict[str, Any]
    benchmark_ids: dict[str, str]  # space benchmark id -> authored benchmark id

    @property
    def serialized(self) -> str:
        """The JSON string the API takes."""
        return to_serialized(self.space)


def stable_id(*parts: str) -> str:
    """32 lowercase hex characters derived from the parts."""
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:32]


def to_serialized(space: dict[str, Any]) -> str:
    """Canonical JSON: sorted keys, no extra whitespace."""
    return json.dumps(canonicalize(space), sort_keys=True, separators=(",", ":"))


def _by_id(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda x: str(x["id"]))


def canonicalize(space: dict[str, Any]) -> dict[str, Any]:
    """Sort every array the API requires sorted. Idempotent."""
    out: dict[str, Any] = json.loads(json.dumps(space))
    if "config" in out and "sample_questions" in out["config"]:
        out["config"]["sample_questions"] = _by_id(out["config"]["sample_questions"])
    ds = out.get("data_sources", {})
    for key in ("tables", "metric_views"):
        if key in ds:
            for src in ds[key]:
                if "column_configs" in src:
                    src["column_configs"] = sorted(
                        src["column_configs"], key=lambda c: str(c["column_name"])
                    )
            ds[key] = sorted(ds[key], key=lambda s: str(s["identifier"]))
    ins = out.get("instructions", {})
    for key in ("text_instructions", "example_question_sqls", "sql_functions", "join_specs"):
        if key in ins:
            ins[key] = _by_id(ins[key])
    for key in ("measures", "filters", "expressions"):
        if key in ins.get("sql_snippets", {}):
            ins["sql_snippets"][key] = _by_id(ins["sql_snippets"][key])
    if "benchmarks" in out:
        out["benchmarks"]["questions"] = _by_id(out["benchmarks"]["questions"])
    return out


def _lines(text: str) -> list[str]:
    """Multi-line text as the API's array-of-strings form (one entry per line)."""
    return [line + "\n" for line in text.strip().split("\n")]


def _placeholders(authored: AuthoredSpace, names: Names) -> dict[str, str]:
    objects = [*authored.metric_views, *authored.tables]
    out = {o: names.fqn(o).replace("`", "") for o in objects}
    # {{fn:name}} for trusted SQL functions, rendered like tables.
    out.update({f"fn_{f}": names.fqn(f).replace("`", "") for f in authored.sql_functions})
    return out


def _render(sql: str, ph: dict[str, str]) -> str:
    return render_sql(sql.replace("{{fn:", "{{fn_"), ph)


def _table_configs(table: str, ont: Ontology, matching: list[str]) -> list[dict[str, Any]]:
    entity = ont.by_table().get(table)
    if entity is None:
        msg = f"Genie table {table!r} is not in the ontology"
        raise ValueError(msg)
    configs = []
    for name, col in entity.columns.items():
        cfg: dict[str, Any] = {"column_name": name, "description": [col.description]}
        if col.synonyms:
            cfg["synonyms"] = list(col.synonyms)
        if name in matching:
            cfg["enable_entity_matching"] = True
            cfg["enable_format_assistance"] = True
        configs.append(cfg)
    unknown = set(matching) - set(entity.columns)
    if unknown:
        msg = f"entity_matching names unknown columns of {table}: {sorted(unknown)}"
        raise ValueError(msg)
    return configs


def _view_configs(view: str, ont: Ontology, matching: list[str]) -> list[dict[str, Any]]:
    mv = ont.metric_views.get(view)
    if mv is None:
        msg = f"Genie metric view {view!r} is not in the ontology"
        raise ValueError(msg)
    dims = {d.name for d in mv.dimensions}
    unknown = set(matching) - dims
    if unknown:
        msg = f"entity_matching names unknown dimensions of {view}: {sorted(unknown)}"
        raise ValueError(msg)
    return [
        {"column_name": d, "enable_entity_matching": True, "enable_format_assistance": True}
        for d in matching
    ]


def compile_space(
    authored: AuthoredSpace, benchmarks: Benchmarks, ont: Ontology, names: Names
) -> CompiledSpace:
    """Build the full serialized_space for one Genie Agent."""
    ph = _placeholders(authored, names)
    tables = []
    for t in authored.tables:
        tables.append(
            {
                "identifier": ph[t],
                "column_configs": _table_configs(t, ont, authored.entity_matching.get(t, [])),
            }
        )
    views = []
    for v in authored.metric_views:
        src: dict[str, Any] = {"identifier": ph[v]}
        cfgs = _view_configs(v, ont, authored.entity_matching.get(v, []))
        if cfgs:
            src["column_configs"] = cfgs
        views.append(src)
    instructions: dict[str, Any] = {
        "text_instructions": [
            {"id": stable_id("text", "main"), "content": _lines(authored.text_instruction)}
        ],
        "example_question_sqls": [
            {
                "id": stable_id("example", ex.question),
                "question": [ex.question],
                "sql": _lines(_render(ex.sql, ph)),
                **({"usage_guidance": [ex.usage_guidance]} if ex.usage_guidance else {}),
            }
            for ex in authored.example_sqls
        ],
    }
    if authored.sql_functions:
        instructions["sql_functions"] = [
            {"id": stable_id("fn", f), "identifier": names.fqn(f).replace("`", "")}
            for f in authored.sql_functions
        ]
    bench_ids: dict[str, str] = {}
    questions = []
    for b in benchmarks.questions:
        bid = stable_id("bench", b.id)
        bench_ids[bid] = b.id
        q: dict[str, Any] = {
            "id": bid,
            "question": [b.question],
            "answer": [{"format": "SQL", "content": _lines(_render(b.sql, ph))}],
        }
        if b.evaluation_note:
            q["evaluation_note"] = [b.evaluation_note]
        questions.append(q)
    space: dict[str, Any] = {
        "version": SPACE_VERSION,
        "config": {
            "sample_questions": [
                {"id": stable_id("sample", s), "question": [s]} for s in authored.sample_questions
            ]
        },
        # The API stores metric views alongside tables (it moves a separate
        # metric_views list into tables), so compile them there and diff clean.
        "data_sources": {"tables": tables + views},
        "instructions": instructions,
        "benchmarks": {"questions": questions},
    }
    _check_ids_unique(space)
    return CompiledSpace(
        authored.title,
        authored.description,
        authored.parent_path,
        canonicalize(space),
        bench_ids,
    )


def _check_ids_unique(space: dict[str, Any]) -> None:
    questions = [q["id"] for q in space["config"]["sample_questions"]] + [
        q["id"] for q in space["benchmarks"]["questions"]
    ]
    ins = space["instructions"]
    instruction_ids = [
        i["id"]
        for key in ("text_instructions", "example_question_sqls", "sql_functions")
        for i in ins.get(key, [])
    ]
    for label, ids in (("question", questions), ("instruction", instruction_ids)):
        if len(ids) != len(set(ids)):
            msg = f"duplicate {label} ids in the compiled space (a repeated question?)"
            raise ValueError(msg)


def diff_spaces(local: dict[str, Any], remote: dict[str, Any]) -> list[str]:
    """Paths where the canonical local and remote spaces differ, for review.

    Remote fields the API adds on its own (absent locally) are ignored, so a
    clean deploy diffs empty.
    """
    out: list[str] = []
    _diff(canonicalize(local), canonicalize(remote), "", out)
    return out


def _diff(a: Any, b: Any, path: str, out: list[str]) -> None:  # noqa: ANN401 - JSON values
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(a):
            if key not in b:
                out.append(f"{path}/{key}: missing in workspace")
            else:
                _diff(a[key], b[key], f"{path}/{key}", out)
        return
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} items locally, {len(b)} in workspace")
            return
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            _diff(x, y, f"{path}[{i}]", out)
        return
    if _norm(a) != _norm(b):
        out.append(f"{path}: {a!r} != {b!r}")


def _norm(v: Any) -> Any:  # noqa: ANN401 - JSON values
    return v.strip() if isinstance(v, str) else v
