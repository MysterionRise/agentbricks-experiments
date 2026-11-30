"""Run the extraction pipeline on a workspace. Thin over ``abx.sql``; the SQL comes
from ``abx.extract.spec``."""

from __future__ import annotations

import io
import json
import logging
from typing import TYPE_CHECKING, Any

from abx.extract import spec as xs
from abx.gen.pdf import render_pdf
from abx.semantic import compile as sc
from abx.sql import run_statement

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient

    from abx.config import Settings
    from abx.gen.world import GeneratedDoc
    from abx.semantic.ontology import Ontology

log = logging.getLogger(__name__)

STAGING = ("doc_parsed", "doc_extractions")


def docs_root(settings: Settings) -> str:
    """Volume folder that holds the generated PDFs."""
    return f"{settings.volume_path}/docs"


def upload_docs(w: WorkspaceClient, settings: Settings, docs: list[GeneratedDoc]) -> int:
    """Render every document and upload it under ``<volume>/docs/<path>``."""
    root = docs_root(settings)
    folders = sorted({d.path.rsplit("/", 1)[0] for d in docs})
    for folder in folders:
        w.files.create_directory(f"{root}/{folder}")
    for doc in docs:
        w.files.upload(f"{root}/{doc.path}", io.BytesIO(render_pdf(doc)), overwrite=True)
    log.info("uploaded %d PDFs to %s", len(docs), root)
    return len(docs)


def run_extraction(
    w: WorkspaceClient,
    wh: str,
    spec: xs.ExtractionSpec,
    ont: Ontology,
    names: sc.Names,
    root: str,
    *,
    fresh: bool = False,
) -> None:
    """Parse new PDFs, extract new fields, rebuild every typed table."""
    by_table = ont.by_table()
    for table in STAGING:
        if fresh:
            run_statement(w, wh, f"DROP TABLE IF EXISTS {names.fqn(table)}")
        run_statement(w, wh, sc.create_table(by_table[table], names, replace=False))
    run_statement(w, wh, xs.parse_sql(spec, names, root), timeout_s=3600)
    log.info("parsed new PDFs into %s", names.fqn("doc_parsed"))
    for doc_type, doc in spec.documents.items():
        run_statement(w, wh, xs.extract_sql(doc_type, doc, names), timeout_s=3600)
        log.info("extracted %s fields", doc_type)
        entity = by_table[doc.table]
        run_statement(w, wh, sc.create_table(entity, names))
        run_statement(
            w, wh, sc.insert_from_query(entity, names, xs.typed_query(doc_type, doc, names))
        )
        log.info("rebuilt %s", names.fqn(doc.table))


def fetch_responses(w: WorkspaceClient, wh: str, names: sc.Names) -> dict[str, dict[str, Any]]:
    """Latest raw response per document, keyed by file stem (the document id)."""
    rows = run_statement(w, wh, xs.latest_responses_sql(names))
    out: dict[str, dict[str, Any]] = {}
    for path, payload in rows:
        if not path:
            continue
        stem = path.rsplit("/", 1)[-1].removesuffix(".pdf")
        out[stem] = json.loads(payload) if payload else {}
    return out
