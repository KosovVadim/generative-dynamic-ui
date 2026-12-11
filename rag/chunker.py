"""Token-aware document chunker with overlap and citation metadata."""

from __future__ import annotations

from dataclasses import dataclass

from rag.ingest import RawDocument


@dataclass(slots=True)
class DocumentChunk:
    """Indexed text chunk linked back to its source document and page/section."""

    chunk_id: str
    doc_id: str
    title: str
    version: str
    page: int | None
    section: str | None
    text: str
    token_count: int


def _get_tokenizer():
    try:
        import tiktoken

        return tiktoken.get_encoding("cl100k_base")
    except Exception:
        return None


_ENCODER = _get_tokenizer()


def count_tokens(text: str) -> int:
    """Count tokens using tiktoken if available, otherwise approximate."""
    if _ENCODER is not None:
        return len(_ENCODER.encode(text))
    return max(1, len(text) // 4)


def _split_segment_text(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    """Split text into overlapping chunks respecting paragraph/word boundaries."""
    if count_tokens(text) <= max_tokens:
        return [text.strip()] if text.strip() else []

    words = text.split()
    if not words:
        return []

    chunks: list[str] = []
    # Approximate words per token (~0.75 for mixed EN/RU)
    words_per_chunk = max(40, int(max_tokens * 0.7))
    overlap_words = max(8, int(overlap_tokens * 0.7))
    step = max(10, words_per_chunk - overlap_words)

    start = 0
    while start < len(words):
        end = min(len(words), start + words_per_chunk)
        chunk_text = " ".join(words[start:end]).strip()
        if chunk_text:
            chunks.append(chunk_text)
        if end >= len(words):
            break
        start += step
    return chunks


def chunk_document(
    doc: RawDocument,
    chunk_tokens: int = 400,
    overlap_tokens: int = 60,
) -> list[DocumentChunk]:
    """Chunk a RawDocument while preserving page/section provenance."""
    result: list[DocumentChunk] = []
    counter = 0
    for seg in doc.segments:
        parts = _split_segment_text(seg.text, max_tokens=chunk_tokens, overlap_tokens=overlap_tokens)
        for part in parts:
            counter += 1
            result.append(
                DocumentChunk(
                    chunk_id=f"{doc.doc_id}#c{counter}",
                    doc_id=doc.doc_id,
                    title=doc.title,
                    version=doc.version,
                    page=seg.page,
                    section=seg.section,
                    text=part,
                    token_count=count_tokens(part),
                )
            )
    return result
