"""Compile the ontology into SQL: tables with comments and keys, tags, foreign keys,
metric views. Pure functions over text; ``abx.semantic.apply`` runs the result.

Every table, whatever its kind, is created the same way. The compiler emits
``CREATE OR REPLACE TABLE`` with typed, commented columns, ``NOT NULL`` on
primary-key columns and a ``PRIMARY KEY ... RELY`` constraint, then fills it
with ``INSERT INTO ... BY NAME``. Only the query differs:

* ``read_files`` over the generated CSV for base tables;
* a SQL file under ``sql/derived`` for derived tables;
* the extraction pipeline for extracted tables.

Foreign keys are added once every table exists, and dropped before tables are
replaced, because a primary key that a foreign key references cannot be
dropped.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    from abx.semantic.ontology import Entity, MetricView, Ontology

TAG_PROJECT = ("project", "abx")


@dataclass(frozen=True)
class Names:
    """Where a pack's objects live."""

    catalog: str
    schema: str

    def fqn(self, obj: str) -> str:
        """``catalog.schema.obj``, backtick-quoted per part."""
        return f"`{self.catalog}`.`{self.schema}`.`{obj}`"


def sql_str(text: str) -> str:
    """A SQL string literal with backslashes and quotes escaped."""
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def schema_string(entity: Entity) -> str:
    """``col TYPE, ...`` for ``read_files(schema => ...)``."""
    return ", ".join(f"{name} {col.type}" for name, col in entity.columns.items())


def create_table(entity: Entity, names: Names, *, replace: bool = True) -> str:
    """``CREATE OR REPLACE TABLE`` (or ``IF NOT EXISTS`` for incremental state) with
    comments, NOT NULL keys and the primary key."""
    lines = []
    for name, col in entity.columns.items():
        not_null = " NOT NULL" if name in entity.primary_key else ""
        lines.append(f"  {name} {col.type}{not_null} COMMENT {sql_str(col.description)}")
    pk = ", ".join(entity.primary_key)
    lines.append(f"  CONSTRAINT pk_{entity.table} PRIMARY KEY ({pk}) RELY")
    body = ",\n".join(lines)
    verb = "CREATE OR REPLACE TABLE" if replace else "CREATE TABLE IF NOT EXISTS"
    return f"{verb} {names.fqn(entity.table)} (\n{body}\n)\nCOMMENT {sql_str(entity.description)}"


def insert_from_csv(entity: Entity, names: Names, csv_path: str) -> str:
    """Fill a base table from its generated CSV in the volume."""
    return (
        f"INSERT INTO {names.fqn(entity.table)} BY NAME\n"  # nosec B608 - names from the ontology
        f"SELECT * FROM read_files(\n"
        f"  {sql_str(csv_path)},\n"
        # multiLine + escape='"' read Python's csv quoting (newlines, doubled quotes).
        f"  format => 'csv', header => true, mode => 'FAILFAST',\n"
        f"  multiLine => true, escape => '\"',\n"
        f"  schema => {sql_str(schema_string(entity))}\n"
        f")"
    )


def insert_from_query(entity: Entity, names: Names, query: str) -> str:
    """Fill a derived or extracted table from a SELECT."""
    return f"INSERT INTO {names.fqn(entity.table)} BY NAME\n{query.strip().rstrip(';')}"


def tag_statements(entity: Entity, names: Names) -> list[str]:
    """Table tags (data class, domain, project) and column tags where a column's
    class differs from the table's."""
    table = names.fqn(entity.table)
    tags = {
        "data_class": entity.data_class,
        "business_domain": entity.domain,
        TAG_PROJECT[0]: TAG_PROJECT[1],
    }
    pairs = ", ".join(f"{sql_str(k)} = {sql_str(v)}" for k, v in tags.items())
    out = [f"ALTER TABLE {table} SET TAGS ({pairs})"]
    for name, col in entity.columns.items():
        if col.data_class and col.data_class != entity.data_class:
            out.append(
                f"ALTER TABLE {table} ALTER COLUMN {name} "
                f"SET TAGS ({sql_str('data_class')} = {sql_str(col.data_class)})"
            )
    return out


def foreign_key_statements(ont: Ontology, names: Names) -> list[str]:
    """``ADD CONSTRAINT ... FOREIGN KEY`` for every declared relationship."""
    out = []
    for entity in ont.entities.values():
        for fk in entity.foreign_keys:
            target = ont.entities[fk.references]
            cols = ", ".join(fk.columns)
            ref_cols = ", ".join(target.primary_key)
            out.append(
                f"ALTER TABLE {names.fqn(entity.table)} ADD CONSTRAINT "
                f"{fk_name(entity.table, fk.columns)} FOREIGN KEY ({cols}) "
                f"REFERENCES {names.fqn(target.table)} ({ref_cols})"
            )
    return out


def fk_name(table: str, columns: list[str]) -> str:
    """Stable constraint name for a foreign key."""
    return f"fk_{table}_{'_'.join(columns)}"


def drop_foreign_keys(existing: list[tuple[str, str]], names: Names) -> list[str]:
    """Drop the given (table, constraint) foreign keys, as read from information_schema."""
    return [
        f"ALTER TABLE {names.fqn(table)} DROP CONSTRAINT IF EXISTS {constraint}"
        for table, constraint in sorted(existing)
    ]


def _format(measure_currency: str | None, percent: bool) -> dict[str, Any] | None:
    if measure_currency:
        return {
            "type": "currency",
            "currency_code": measure_currency,
            "decimal_places": {"type": "max", "places": 0},
        }
    if percent:
        return {"type": "percentage", "decimal_places": {"type": "exact", "places": 1}}
    return None


def metric_view_yaml(mv: MetricView, names: Names) -> str:
    """Metric view YAML (version 1.1) with fully qualified sources."""
    doc: dict[str, Any] = {
        "version": "1.1",
        "comment": mv.comment,
        "source": names.fqn(mv.source).replace("`", ""),
    }
    if mv.joins:
        doc["joins"] = [
            {"name": j.name, "source": names.fqn(j.source).replace("`", ""), "on": j.on}
            for j in mv.joins
        ]
    dims = []
    for d in mv.dimensions:
        item: dict[str, Any] = {"name": d.name, "expr": d.expr}
        if d.comment:
            item["comment"] = d.comment
        if d.synonyms:
            item["synonyms"] = d.synonyms[:10]
        dims.append(item)
    doc["dimensions"] = dims
    measures = []
    for m in mv.measures:
        item = {"name": m.name, "expr": m.expr}
        if m.comment:
            item["comment"] = m.comment
        if m.synonyms:
            item["synonyms"] = m.synonyms[:10]
        fmt = _format(m.currency, m.percent)
        if fmt:
            item["format"] = fmt
        measures.append(item)
    doc["measures"] = measures
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=1000)


def metric_view_statement(name: str, mv: MetricView, names: Names) -> str:
    """``CREATE OR REPLACE VIEW ... WITH METRICS LANGUAGE YAML``."""
    body = metric_view_yaml(mv, names)
    return f"CREATE OR REPLACE VIEW {names.fqn(name)}\nWITH METRICS\nLANGUAGE YAML\nAS $$\n{body}$$"


def metric_view_statements(ont: Ontology, names: Names) -> list[str]:
    """One statement per metric view, in declaration order."""
    return [metric_view_statement(n, mv, names) for n, mv in ont.metric_views.items()]
