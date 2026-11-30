from pathlib import Path
from unittest.mock import MagicMock

from databricks.sdk.errors import NotFound
from databricks.sdk.service.vectorsearch import (
    EndpointInfo,
    EndpointStatus,
    EndpointStatusState,
    VectorIndex,
    VectorIndexStatus,
)

from abx import search
from abx.semantic.compile import Names

NAMES = Names("abx_demo", "novaclean")


def test_chunks_follow_sections_and_carry_titles():
    text = (
        "# Approval matrix\n\nIntro line.\n\n## 1. Limits\n\nUp to GBP 25,000.\n\n"
        "## 2. Rules\n\nNo splitting."
    )
    chunks = search.chunk_markdown("06-approval-matrix", text)
    assert [c.section for c in chunks] == ["Overview", "1. Limits", "2. Rules"]
    assert chunks[1].chunk_id == "06-approval-matrix#01"
    assert chunks[1].text.startswith("Approval matrix - 1. Limits\n\nUp to GBP 25,000.")


def test_long_sections_split_on_paragraphs():
    body = "\n\n".join(f"Paragraph {i} " + "x" * 300 for i in range(10))
    chunks = search.chunk_markdown("d", f"# T\n\n## S\n\n{body}", max_chars=1000)
    assert len(chunks) > 3
    assert all(len(c.text) < 1200 for c in chunks)


def test_repo_corpus_chunks_and_csv(repo_root: Path):
    chunks = search.chunk_corpus(repo_root / "packs" / "novaclean" / "corpus")
    assert len(chunks) > 50
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert search.chunks_csv(chunks[:1]).startswith(b"chunk_id,doc_id,title,section,text\n")


def test_ensure_endpoint_creates_when_missing():
    w = MagicMock()
    online = EndpointInfo(
        name="e", endpoint_status=EndpointStatus(state=EndpointStatusState.ONLINE)
    )
    w.vector_search_endpoints.get_endpoint.side_effect = [NotFound("no"), online]
    search.ensure_endpoint(w, "e", sleep=lambda _: None)
    w.vector_search_endpoints.create_endpoint.assert_called_once()


def test_ensure_index_creates_or_syncs():
    w = MagicMock()
    w.vector_search_indexes.get_index.side_effect = NotFound("no")
    assert search.ensure_index(w, "e", NAMES) == "abx_demo.novaclean.policy_chunks_index"
    spec = w.vector_search_indexes.create_index.call_args.kwargs["delta_sync_index_spec"]
    assert spec.source_table == "abx_demo.novaclean.policy_chunks"
    assert spec.embedding_source_columns[0].embedding_model_endpoint_name == search.EMBEDDING_MODEL
    w = MagicMock()
    search.ensure_index(w, "e", NAMES)
    w.vector_search_indexes.sync_index.assert_called_once()


def test_wait_index_ready_needs_every_row():
    w = MagicMock()
    w.vector_search_indexes.get_index.side_effect = [
        VectorIndex(name="i", status=VectorIndexStatus(ready=True, indexed_row_count=5)),
        VectorIndex(name="i", status=VectorIndexStatus(ready=True, indexed_row_count=10)),
    ]
    search.wait_index_ready(w, "i", 10, sleep=lambda _: None)
    assert w.vector_search_indexes.get_index.call_count == 2
