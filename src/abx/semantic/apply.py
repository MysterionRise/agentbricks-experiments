"""Run the compiled ontology against a workspace. Thin: every SQL text comes from
``abx.semantic.compile``; this module only decides order and what already exists.
"""

from __future__ import annotations

import io
import logging
from typing import TYPE_CHECKING

from abx.semantic import compile as sc
from abx.sql import render_sql, run_statement

if TYPE_CHECKING:
    from pathlib import Path

    from databricks.sdk import WorkspaceClient

    from abx.config import Settings
    from abx.semantic.ontology import Ontology

log = logging.getLogger(__name__)


class WarehouseNotFoundError(LookupError):
    """No SQL warehouse id configured and none found by name."""


def resolve_warehouse(w: WorkspaceClient, settings: Settings) -> str:
    """``ABX_SQL_WAREHOUSE_ID`` if set, else the warehouse named ``ABX_WAREHOUSE_NAME``."""
    if settings.sql_warehouse_id:
        return settings.sql_warehouse_id
    for wh in w.warehouses.list():
        if wh.name == settings.warehouse_name and wh.id:
            return wh.id
    msg = (
        f"no SQL warehouse: set ABX_SQL_WAREHOUSE_ID or create one named "
        f"{settings.warehouse_name!r}"
    )
    raise WarehouseNotFoundError(msg)


def names_for(settings: Settings) -> sc.Names:
    """The pack's catalog and schema."""
    return sc.Names(settings.catalog, settings.schema_name)


def existing_tables(w: WorkspaceClient, wh: str, names: sc.Names) -> set[str]:
    """Tables and views already in the schema."""
    rows = run_statement(
        w,
        wh,
        "SELECT table_name FROM system.information_schema.tables "
        "WHERE table_catalog = :catalog AND table_schema = :schema",
        {"catalog": names.catalog, "schema": names.schema},
    )
    return {r[0] for r in rows if r[0]}


def existing_foreign_keys(w: WorkspaceClient, wh: str, names: sc.Names) -> list[tuple[str, str]]:
    """``(table, constraint)`` for every foreign key in the schema."""
    rows = run_statement(
        w,
        wh,
        "SELECT table_name, constraint_name FROM system.information_schema.table_constraints "
        "WHERE table_catalog = :catalog AND table_schema = :schema "
        "AND constraint_type = 'FOREIGN KEY'",
        {"catalog": names.catalog, "schema": names.schema},
    )
    return [(r[0], r[1]) for r in rows if r[0] and r[1]]


def drop_foreign_keys(w: WorkspaceClient, wh: str, names: sc.Names) -> int:
    """Drop every foreign key in the schema so tables can be replaced."""
    stmts = sc.drop_foreign_keys(existing_foreign_keys(w, wh, names), names)
    for stmt in stmts:
        run_statement(w, wh, stmt)
    return len(stmts)


def upload_tables(
    w: WorkspaceClient, settings: Settings, files: dict[str, bytes]
) -> dict[str, str]:
    """Upload generated CSVs to ``<volume>/tables/``; return table -> path."""
    folder = f"{settings.volume_path}/tables"
    w.files.create_directory(folder)
    paths = {}
    for table, data in files.items():
        path = f"{folder}/{table}.csv"
        w.files.upload(path, io.BytesIO(data), overwrite=True)
        paths[table] = path
    log.info("uploaded %d CSV files to %s", len(paths), folder)
    return paths


def load_base_tables(
    w: WorkspaceClient, wh: str, ont: Ontology, names: sc.Names, csv_paths: dict[str, str]
) -> None:
    """Replace every base table from its CSV (foreign keys are dropped first)."""
    dropped = drop_foreign_keys(w, wh, names)
    log.info("dropped %d foreign keys before replacing tables", dropped)
    for entity in ont.entities.values():
        if entity.kind != "base":
            continue
        run_statement(w, wh, sc.create_table(entity, names))
        run_statement(w, wh, sc.insert_from_csv(entity, names, csv_paths[entity.table]))
        log.info("loaded %s", names.fqn(entity.table))


def derived_queries(sql_dir: Path, names: sc.Names) -> dict[str, str]:
    """``NN_<table>.sql`` files as table -> rendered SELECT, in file order."""
    out = {}
    for path in sorted(sql_dir.glob("*.sql")):
        table = path.stem.split("_", 1)[1] if path.stem[:2].isdigit() else path.stem
        out[table] = render_sql(
            path.read_text(encoding="utf-8"), {"catalog": names.catalog, "schema": names.schema}
        )
    return out


def build_derived(
    w: WorkspaceClient, wh: str, ont: Ontology, names: sc.Names, sql_dir: Path
) -> list[str]:
    """Create and fill every derived table, in the order of the SQL files."""
    by_table = ont.by_table()
    built = []
    for table, query in derived_queries(sql_dir, names).items():
        entity = by_table.get(table)
        if entity is None or entity.kind != "derived":
            msg = f"{sql_dir}/{table}: no derived entity named {table!r} in the ontology"
            raise ValueError(msg)
        run_statement(w, wh, sc.create_table(entity, names))
        run_statement(w, wh, sc.insert_from_query(entity, names, query))
        built.append(table)
        log.info("built %s", names.fqn(table))
    return built


def create_functions(w: WorkspaceClient, wh: str, names: sc.Names, sql_dir: Path) -> list[str]:
    """Run every ``CREATE OR REPLACE FUNCTION`` file in the folder; return the names."""
    created = []
    for path in sorted(sql_dir.glob("*.sql")):
        stmt = render_sql(
            path.read_text(encoding="utf-8"), {"catalog": names.catalog, "schema": names.schema}
        )
        run_statement(w, wh, stmt)
        created.append(path.stem)
        log.info("function %s", names.fqn(path.stem))
    return created


def apply_semantics(w: WorkspaceClient, wh: str, ont: Ontology, names: sc.Names) -> dict[str, int]:
    """Tags, foreign keys and metric views for every table that exists."""
    present = existing_tables(w, wh, names)
    counts = {"tags": 0, "foreign_keys": 0, "metric_views": 0}
    for entity in ont.entities.values():
        if entity.table not in present:
            log.warning("skipping %s: table not created yet", entity.table)
            continue
        for stmt in sc.tag_statements(entity, names):
            run_statement(w, wh, stmt)
            counts["tags"] += 1
    drop_foreign_keys(w, wh, names)
    by_name = ont.entities
    for entity in ont.entities.values():
        for fk in entity.foreign_keys:
            target = by_name[fk.references]
            if entity.table not in present or target.table not in present:
                continue
            cols, ref = ", ".join(fk.columns), ", ".join(target.primary_key)
            run_statement(
                w,
                wh,
                f"ALTER TABLE {names.fqn(entity.table)} ADD CONSTRAINT "
                f"{sc.fk_name(entity.table, fk.columns)} FOREIGN KEY ({cols}) "
                f"REFERENCES {names.fqn(target.table)} ({ref})",
            )
            counts["foreign_keys"] += 1
    for name, mv in ont.metric_views.items():
        needed = {mv.source, *(j.source for j in mv.joins)}
        if not needed <= present:
            log.warning("skipping metric view %s: missing %s", name, sorted(needed - present))
            continue
        run_statement(w, wh, sc.metric_view_statement(name, mv, names))
        counts["metric_views"] += 1
    log.info("semantics applied: %s", counts)
    return counts
