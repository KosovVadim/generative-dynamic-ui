"""Vector retrievers (local numpy index + pgvector interface) for RAG."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Protocol

import numpy as np

from ai_engine.schemas import SourceRef
from rag.chunker import DocumentChunk, chunk_document
from rag.embedder import Embedder, get_embedder
from rag.ingest import load_documents_from_dir


class VectorRetriever(Protocol):
    """Contract for searching indexed document chunks."""

    def search(self, query: str, top_k: int = 5, min_score: float = 0.08) -> list[SourceRef]:
        ...

    def get_excerpt(self, doc_id: str, page: int | None = None, section: str | None = None) -> SourceRef | None:
        ...


def _terms(text: str) -> set[str]:
    # Hash collisions alone must not qualify a page as evidence. Allow inflected words.
    return {word[:5] for word in re.findall(r"[a-zа-яё0-9]+", text.lower())
            if (len(word) >= 4 or word.isdigit()) and word not in {
                "какие", "какой", "есть", "можно", "нужно", "what", "with", "from", "that", "this", "does"
            }}


class LocalVectorRetriever:
    """File-backed numpy cosine similarity index for prototype & offline tests."""

    def __init__(self, index_path: Path, embedder: Embedder | None = None) -> None:
        self.index_path = index_path
        self.embedder = embedder or get_embedder("local")
        self.chunks: list[DocumentChunk] = []
        self.vectors: np.ndarray = np.zeros((0, self.embedder.dim), dtype=np.float32)
        if self.index_path.exists():
            self.load()

    def build_from_dir(self, docs_dir: Path, chunk_tokens: int = 400, overlap_tokens: int = 60) -> int:
        """Ingest, chunk, embed, and persist all documents from docs_dir."""
        docs = load_documents_from_dir(docs_dir)
        all_chunks: list[DocumentChunk] = []
        for doc in docs:
            all_chunks.extend(chunk_document(doc, chunk_tokens=chunk_tokens, overlap_tokens=overlap_tokens))

        self.chunks = all_chunks
        if all_chunks:
            self.vectors = self.embedder.embed([c.text for c in all_chunks])
        else:
            self.vectors = np.zeros((0, self.embedder.dim), dtype=np.float32)

        self.save()
        return len(all_chunks)

    def save(self) -> None:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "dim": self.embedder.dim,
            "chunks": [asdict(c) for c in self.chunks],
            "vectors": self.vectors.tolist(),
        }
        self.index_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def load(self) -> None:
        payload = json.loads(self.index_path.read_text(encoding="utf-8"))
        self.chunks = [DocumentChunk(**item) for item in payload.get("chunks", [])]
        raw_vecs = payload.get("vectors", [])
        if raw_vecs:
            self.vectors = np.asarray(raw_vecs, dtype=np.float32)
        else:
            self.vectors = np.zeros((0, self.embedder.dim), dtype=np.float32)

    def search(self, query: str, top_k: int = 5, min_score: float = 0.08) -> list[SourceRef]:
        if not self.chunks or self.vectors.shape[0] == 0:
            return []

        q_vec = self.embedder.embed([query])[0]
        scores = self.vectors @ q_vec
        ranked_indices = np.argsort(scores)[::-1]

        results: list[SourceRef] = []
        terms = _terms(query)
        for idx in ranked_indices:
            if len(results) >= top_k:
                break
            score = float(scores[idx])
            if score < min_score:
                continue
            chunk = self.chunks[int(idx)]
            if terms and terms.isdisjoint(_terms(chunk.text + " " + (chunk.section or ""))):
                continue
            results.append(
                SourceRef(
                    source_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    title=chunk.title,
                    version=chunk.version,
                    page=chunk.page,
                    section=chunk.section,
                    excerpt=chunk.text,
                    relevance=round(score, 4),
                )
            )
        return results

    def get_excerpt(
        self,
        doc_id: str,
        page: int | None = None,
        section: str | None = None,
    ) -> SourceRef | None:
        for chunk in self.chunks:
            if chunk.doc_id != doc_id:
                continue
            if page is not None and chunk.page != page:
                continue
            if section is not None and chunk.section != section:
                continue
            return SourceRef(
                source_id=chunk.chunk_id,
                doc_id=chunk.doc_id,
                title=chunk.title,
                version=chunk.version,
                page=chunk.page,
                section=chunk.section,
                excerpt=chunk.text,
                relevance=1.0,
            )
        return None
