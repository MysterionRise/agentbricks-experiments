"""Policy retrieval: chunk the pack's corpus, index it with AI Search, expose a UC function.

``chunk_markdown`` is pure: one chunk per ``##`` section, split further on
paragraph boundaries when a section is long, each chunk carrying its document
title and section heading so a retrieved passage can be cited. The rest is thin
over the Vector Search (AI Search) SDK: an endpoint, a Delta Sync index with
managed embeddings over ``policy_chunks``, and ``policy_search`` built on the
``vector_search()`` SQL function, so agents and Genie call retrieval as a
governed UC function.
"""

from __future__ import annotations

import io
import logging
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from databricks.sdk.errors import NotFound
from databricks.sdk.service.vectorsearch import (
    DeltaSyncVectorIndexSpecRequest,
    EmbeddingSourceColumn,
    EndpointStatusState,
    EndpointType,
    PipelineType,
    VectorIndexType,
)

from abx.gen.csvio import to_csv
from abx.poll import poll_until
from abx.semantic import compile as sc
from abx.sql import render_sql, run_statement

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from databricks.sdk import WorkspaceClient

    from abx.config import Settings
    from abx.semantic.ontology import Ontology

log = logging.getLogger(__name__)

EMBEDDING_MODEL = "databricks-gte-large-en"
CHUNK_COLUMNS = ["chunk_id", "doc_id", "title", "section", "text"]


@dataclass(frozen=True)
class Chunk:
    """A citable passage of one policy document."""

    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str


def chunk_markdown(doc_id: str, text: str, max_chars: int = 1800) -> list[Chunk]:
    """Split a markdown document into section chunks of at most ``max_chars``."""
    lines = text.strip().splitlines()
    title = lines[0].lstrip("# ").strip() if lines and lines[0].startswith("#") else doc_id
    sections: list[tuple[str, list[str]]] = [("Overview", [])]
    for line in lines[1:]:
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        else:
            sections[-1][1].append(line)
    chunks: list[Chunk] = []
    for heading, body in sections:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", "\n".join(body)) if p.strip()]
        if not paragraphs:
            continue
        buf: list[str] = []
        for para in paragraphs:
            if buf and len("\n\n".join([*buf, para])) > max_chars:
                chunks.append(_chunk(doc_id, title, heading, buf, len(chunks)))
                buf = []
            buf.append(para)
        chunks.append(_chunk(doc_id, title, heading, buf, len(chunks)))
    return chunks


def _chunk(doc_id: str, title: str, heading: str, paras: list[str], n: int) -> Chunk:
    body = "\n\n".join(paras)
    return Chunk(f"{doc_id}#{n:02d}", doc_id, title, heading, f"{title} - {heading}\n\n{body}")


def chunk_corpus(corpus_dir: Path) -> list[Chunk]:
    """Every markdown file in the corpus folder, in name order."""
    out: list[Chunk] = []
    for path in sorted(corpus_dir.glob("*.md")):
        out.extend(chunk_markdown(path.stem, path.read_text(encoding="utf-8")))
    return out


def chunks_csv(chunks: list[Chunk]) -> bytes:
    """Chunks as CSV in the policy_chunks column order."""
    return to_csv([c.__dict__ for c in chunks], CHUNK_COLUMNS)


# ------------------------------------------------------------------ workspace


def index_name(names: sc.Names) -> str:
    """Three-part name of the policy index."""
    return f"{names.catalog}.{names.schema}.policy_chunks_index"


def load_chunks(
    w: WorkspaceClient,
    wh: str,
    settings: Settings,
    ont: Ontology,
    names: sc.Names,
    corpus_dir: Path,
) -> int:
    """Upload the corpus and its chunks to the volume and replace ``policy_chunks``."""
    folder = f"{settings.volume_path}/corpus"
    w.files.create_directory(folder)
    for path in sorted(corpus_dir.glob("*.md")):
        w.files.upload(f"{folder}/{path.name}", io.BytesIO(path.read_bytes()), overwrite=True)
    chunks = chunk_corpus(corpus_dir)
    csv_path = f"{settings.volume_path}/tables/policy_chunks.csv"
    w.files.upload(csv_path, io.BytesIO(chunks_csv(chunks)), overwrite=True)
    entity = ont.by_table()["policy_chunks"]
    run_statement(w, wh, sc.create_table(entity, names))
    run_statement(w, wh, sc.insert_from_csv(entity, names, csv_path))
    run_statement(
        w,
        wh,
        f"ALTER TABLE {names.fqn('policy_chunks')} "
        "SET TBLPROPERTIES (delta.enableChangeDataFeed = true)",
    )
    log.info("loaded %d policy chunks", len(chunks))
    return len(chunks)


def ensure_endpoint(
    w: WorkspaceClient,
    name: str,
    *,
    timeout_s: float = 1800,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Create the AI Search endpoint if missing and wait until it is ONLINE."""
    try:
        w.vector_search_endpoints.get_endpoint(name)
    except NotFound:
        log.info("creating AI Search endpoint %s", name)
        w.vector_search_endpoints.create_endpoint(name, EndpointType.STANDARD)
    poll_until(
        lambda: w.vector_search_endpoints.get_endpoint(name),
        done=lambda e: bool(
            e.endpoint_status and e.endpoint_status.state == EndpointStatusState.ONLINE
        ),
        what=f"AI Search endpoint {name}",
        describe=lambda e: str(e.endpoint_status.state if e.endpoint_status else None),
        timeout_s=timeout_s,
        poll_s=20,
        sleep=sleep,
    )


def ensure_index(w: WorkspaceClient, endpoint: str, names: sc.Names) -> str:
    """Create the Delta Sync index (managed embeddings) or trigger a sync of it."""
    name = index_name(names)
    try:
        w.vector_search_indexes.get_index(name)
    except NotFound:
        log.info("creating index %s", name)
        w.vector_search_indexes.create_index(
            name,
            endpoint,
            "chunk_id",
            VectorIndexType.DELTA_SYNC,
            delta_sync_index_spec=DeltaSyncVectorIndexSpecRequest(
                source_table=f"{names.catalog}.{names.schema}.policy_chunks",
                pipeline_type=PipelineType.TRIGGERED,
                embedding_source_columns=[
                    EmbeddingSourceColumn(
                        name="text", embedding_model_endpoint_name=EMBEDDING_MODEL
                    )
                ],
                columns_to_sync=CHUNK_COLUMNS,
            ),
        )
        return name
    w.vector_search_indexes.sync_index(name)
    log.info("sync started for %s", name)
    return name


def wait_index_ready(
    w: WorkspaceClient,
    name: str,
    expected_rows: int,
    *,
    timeout_s: float = 2400,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Wait until the index is ready and has indexed every chunk."""

    def rows(idx: object) -> int:
        status = getattr(idx, "status", None)
        return int(getattr(status, "indexed_row_count", 0) or 0)

    poll_until(
        lambda: w.vector_search_indexes.get_index(name),
        done=lambda i: bool(i.status and i.status.ready) and rows(i) >= expected_rows,
        what=f"index {name}",
        describe=lambda i: (
            f"ready={bool(i.status and i.status.ready)} rows={rows(i)}/{expected_rows}"
        ),
        timeout_s=timeout_s,
        poll_s=30,
        sleep=sleep,
    )


def create_search_function(w: WorkspaceClient, wh: str, names: sc.Names, sql_path: Path) -> None:
    """Create ``policy_search`` over the index."""
    stmt = render_sql(
        sql_path.read_text(encoding="utf-8"),
        {"catalog": names.catalog, "schema": names.schema, "index": index_name(names)},
    )
    run_statement(w, wh, stmt)
    log.info("function %s", names.fqn("policy_search"))
