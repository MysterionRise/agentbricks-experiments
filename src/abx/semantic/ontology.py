"""The ontology model: entities, columns, keys, data classes and metric views.

``load_ontology`` parses a pack's ``ontology.yaml`` into typed models and
``check`` returns every integrity problem at once: foreign keys to unknown
entities, keys naming missing columns, unknown data classes or domains,
duplicate table names, metric views over undeclared tables. A clean ``check``
is what lets the compiler emit DDL without surprises.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from pathlib import Path

EntityKind = Literal["base", "derived", "extracted"]

_SQL_TYPE = re.compile(
    r"^(STRING|INT|BIGINT|DOUBLE|DATE|TIMESTAMP|BOOLEAN|VARIANT|DECIMAL\(\d+,\s*\d+\))$"
)
_IDENT = re.compile(r"^[a-z][a-z0-9_]*$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Column(_Strict):
    """One column: SQL type, description, optional synonyms and data class."""

    type: str
    description: str
    synonyms: list[str] = Field(default_factory=list)
    data_class: str | None = Field(default=None, alias="class")


class ForeignKey(_Strict):
    """``columns`` reference the primary key of entity ``references``."""

    columns: list[str]
    references: str


class Entity(_Strict):
    """A table and what it means."""

    table: str
    kind: EntityKind
    domain: str
    data_class: str = Field(alias="class")
    description: str
    synonyms: list[str] = Field(default_factory=list)
    primary_key: list[str]
    columns: dict[str, Column]
    foreign_keys: list[ForeignKey] = Field(default_factory=list)

    def column_class(self, name: str) -> str:
        """A column's data class: its own, else the table's."""
        return self.columns[name].data_class or self.data_class


class GlossaryTerm(_Strict):
    """A business term with its synonyms."""

    term: str
    definition: str
    synonyms: list[str] = Field(default_factory=list)


class MvJoin(_Strict):
    """A many-to-one join in a metric view. ``on`` uses ``source.`` and the alias."""

    name: str
    source: str
    on: str


class MvDimension(_Strict):
    """A metric view dimension."""

    name: str
    expr: str
    synonyms: list[str] = Field(default_factory=list)
    comment: str | None = None


class MvMeasure(_Strict):
    """A metric view measure. ``currency`` or ``percent`` set the display format."""

    name: str
    expr: str
    synonyms: list[str] = Field(default_factory=list)
    comment: str | None = None
    currency: str | None = None
    percent: bool = False


class MetricView(_Strict):
    """A governed KPI definition over one fact table."""

    comment: str
    source: str
    joins: list[MvJoin] = Field(default_factory=list)
    dimensions: list[MvDimension]
    measures: list[MvMeasure]


class Ontology(_Strict):
    """The whole semantic contract of a pack."""

    version: int
    company: str
    currency: str
    domains: dict[str, str]
    data_classes: dict[str, str]
    glossary: list[GlossaryTerm] = Field(default_factory=list)
    entities: dict[str, Entity]
    metric_views: dict[str, MetricView] = Field(default_factory=dict)

    def by_table(self) -> dict[str, Entity]:
        """Entities keyed by table name."""
        return {e.table: e for e in self.entities.values()}

    def tables(self, *kinds: EntityKind) -> list[str]:
        """Table names, optionally only of the given kinds, in declaration order."""
        return [e.table for e in self.entities.values() if not kinds or e.kind in kinds]


def load_ontology(path: Path) -> Ontology:
    """Parse and validate the YAML structure (not cross-references; see ``check``)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Ontology.model_validate(data)


def check(ont: Ontology) -> list[str]:
    """Every cross-reference problem in the ontology, as readable messages."""
    problems: list[str] = []
    tables: dict[str, str] = {}
    for name, ent in ont.entities.items():
        where = f"entity {name}"
        if not _IDENT.match(ent.table):
            problems.append(f"{where}: table name {ent.table!r} is not a lowercase identifier")
        if ent.table in tables:
            problems.append(f"{where}: table {ent.table} also declared by {tables[ent.table]}")
        tables[ent.table] = name
        if ent.domain not in ont.domains:
            problems.append(f"{where}: unknown domain {ent.domain!r}")
        if ent.data_class not in ont.data_classes:
            problems.append(f"{where}: unknown data class {ent.data_class!r}")
        if not ent.primary_key:
            problems.append(f"{where}: no primary key")
        for key_col in ent.primary_key:
            if key_col not in ent.columns:
                problems.append(f"{where}: primary key column {key_col!r} is not declared")
        for col_name, col in ent.columns.items():
            if not _IDENT.match(col_name):
                problems.append(f"{where}: column {col_name!r} is not a lowercase identifier")
            if not _SQL_TYPE.match(col.type):
                problems.append(f"{where}.{col_name}: unsupported type {col.type!r}")
            if col.data_class is not None and col.data_class not in ont.data_classes:
                problems.append(f"{where}.{col_name}: unknown data class {col.data_class!r}")
        for fk in ent.foreign_keys:
            target = ont.entities.get(fk.references)
            if target is None:
                problems.append(f"{where}: foreign key to unknown entity {fk.references!r}")
                continue
            if len(fk.columns) != len(target.primary_key):
                problems.append(
                    f"{where}: foreign key {fk.columns} does not match "
                    f"{fk.references} primary key {target.primary_key}"
                )
            for fk_col in fk.columns:
                if fk_col not in ent.columns:
                    problems.append(f"{where}: foreign key column {fk_col!r} is not declared")
    for mv_name, mv in ont.metric_views.items():
        where = f"metric view {mv_name}"
        for src in [mv.source, *(j.source for j in mv.joins)]:
            if src not in tables:
                problems.append(f"{where}: source {src!r} is not a declared table")
        aliases = [j.name for j in mv.joins]
        if len(set(aliases)) != len(aliases):
            problems.append(f"{where}: duplicate join alias")
        fact = ont.by_table().get(mv.source)
        if fact is not None:
            for alias in aliases:
                clash = [c for c in fact.columns if c.startswith(alias)]
                if clash:
                    problems.append(f"{where}: join alias {alias!r} prefixes column {clash[0]!r}")
        names = [d.name for d in mv.dimensions] + [m.name for m in mv.measures]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            problems.append(f"{where}: duplicate field names {dupes}")
        for m in mv.measures:
            if m.currency and m.percent:
                problems.append(f"{where}.{m.name}: both currency and percent format")
    return problems
