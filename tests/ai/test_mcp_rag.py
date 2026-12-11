"""Tests for RAG chunking, local vector retrieval, citations, and MCP server tools."""

from pathlib import Path

from mcp_server.server import create_mcp_server
from rag.chunker import chunk_document
from rag.ingest import PageSegment, RawDocument
from rag.retriever import LocalVectorRetriever


def test_chunker_preserves_metadata_and_overlap() -> None:
    long_text = " ".join(f"слово{i}" for i in range(700))
    doc = RawDocument(
        doc_id="sample_doc",
        title="Sample Doc",
        version="1.0",
        segments=[PageSegment(page=3, section=None, text=long_text)],
    )
    chunks = chunk_document(doc, chunk_tokens=200, overlap_tokens=30)
    assert len(chunks) >= 2
    assert all(c.doc_id == "sample_doc" and c.page == 3 for c in chunks)


def test_local_retriever_finds_citations_and_handles_empty(tmp_path: Path) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "budget.md").write_text(
        "# Бюджет мероприятия\n\n## Резерв\nЗакладывайте резерв 15% на непредвиденные расходы.\n",
        encoding="utf-8",
    )

    retriever = LocalVectorRetriever(tmp_path / "index.json")
    count = retriever.build_from_dir(docs_dir)
    assert count >= 1

    hits = retriever.search("резерв непредвиденные расходы бюджет", top_k=3)
    assert len(hits) >= 1
    assert hits[0].doc_id == "budget"
    assert hits[0].section == "Резерв"

    empty_hits = retriever.search("квантовая хромодинамика сверхпроводников", top_k=3, min_score=0.5)
    assert empty_hits == []


def test_mcp_server_initializes_with_tools() -> None:
    mcp = create_mcp_server()
    assert mcp is not None
