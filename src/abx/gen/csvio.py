"""Stable CSV and ground-truth serialisation for generated tables.

Column order comes from the ontology, so the CSV header and the table schema
always agree. Values are written so ``read_files(... format => 'csv')`` with an
explicit schema parses them exactly: booleans as ``true``/``false``, NULL as an
empty field, dates as ISO strings.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

    from abx.gen.world import World
    from abx.semantic.ontology import Ontology


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(round(value, 6))
    return str(value)


def to_csv(rows: Sequence[dict[str, Any]], columns: Sequence[str]) -> bytes:
    """Rows as UTF-8 CSV with a header, in ``columns`` order. Extra keys raise."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(columns)
    allowed = set(columns)
    for row in rows:
        extra = set(row) - allowed
        if extra:
            msg = f"row has columns the ontology does not declare: {sorted(extra)}"
            raise ValueError(msg)
        writer.writerow([_cell(row.get(c)) for c in columns])
    return buf.getvalue().encode("utf-8")


def table_files(world: World, ont: Ontology) -> dict[str, bytes]:
    """CSV bytes for every generated base table, keyed by table name."""
    by_table = ont.by_table()
    out: dict[str, bytes] = {}
    for name, rows in world.tables.items():
        entity = by_table.get(name)
        if entity is None or entity.kind != "base":
            msg = f"generated table {name!r} is not a base table in the ontology"
            raise ValueError(msg)
        out[name] = to_csv(rows, list(entity.columns))
    missing = sorted(set(ont.tables("base")) - set(out))
    if missing:
        msg = f"ontology base tables the generator did not produce: {missing}"
        raise ValueError(msg)
    return out


def ground_truth_json(world: World, files: dict[str, bytes]) -> str:
    """The committed ground truth: stories, deduction labels, GTN oracle, doc fields.

    ``table_sha8`` pins every generated table, so a generator change that moves
    the data shows up as a diff of this file in review.
    """
    doc_fields = {
        d.doc_id: {"doc_type": d.doc_type, "path": d.path, **d.fields} for d in world.docs
    }
    payload = {
        "stories": world.truth["stories"],
        "row_counts": world.truth["row_counts"],
        "table_sha8": {k: hashlib.sha256(v).hexdigest()[:8] for k, v in sorted(files.items())},
        "deductions": world.truth["deductions"],
        "gtn_quarterly": world.truth["gtn_quarterly"],
        "documents": dict(sorted(doc_fields.items())),
    }
    return json.dumps(payload, indent=1, sort_keys=True) + "\n"
