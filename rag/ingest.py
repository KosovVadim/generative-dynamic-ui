"""Document ingestion for PDF, Markdown, and plain text files."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class PageSegment:
    """A single page (PDF) or heading section (Markdown/text) of a document."""

    page: int | None
    section: str | None
    text: str


@dataclass(slots=True)
class RawDocument:
    """Parsed source document with metadata and ordered segments."""

    doc_id: str
    title: str
    version: str
    segments: list[PageSegment]


def _parse_markdown(text: str) -> list[PageSegment]:
    """Split markdown text by level 1-3 headings into sections."""
    lines = text.splitlines()
    segments: list[PageSegment] = []
    current_section: str | None = "Общие положения"
    buffer: list[str] = []

    for line in lines:
        heading_match = re.match(r"^(#{1,3})\s+(.+)$", line.strip())
        if heading_match:
            body = "\n".join(buffer).strip()
            if body:
                segments.append(PageSegment(page=None, section=current_section, text=body))
            current_section = heading_match.group(2).strip()
            buffer = []
        else:
            buffer.append(line)

    tail = "\n".join(buffer).strip()
    if tail:
        segments.append(PageSegment(page=None, section=current_section, text=tail))
    return segments


def _parse_pdf(path: Path) -> list[PageSegment]:
    """Extract per-page text from PDF using PyMuPDF."""
    try:
        import pymupdf as fitz  # type: ignore[import-untyped]
    except ImportError as exc:
        raise RuntimeError("PyMuPDF is required to parse PDF files.") from exc

    segments: list[PageSegment] = []
    with fitz.open(path) as doc:
        for idx, page in enumerate(doc, start=1):
            page_text = page.get_text("text").strip()
            if page_text:
                segments.append(PageSegment(page=idx, section=None, text=page_text))
    return segments


def load_document(path: Path, version: str = "1.0") -> RawDocument:
    """Load a single PDF, Markdown, or TXT file into a RawDocument."""
    suffix = path.suffix.lower()
    doc_id = path.stem

    if suffix == ".pdf":
        segments = _parse_pdf(path)
        title = path.stem.replace("_", " ").title()
    elif suffix in {".md", ".markdown", ".txt"}:
        content = path.read_text(encoding="utf-8")
        first_h1 = re.search(r"^#\s+(.+)$", content, flags=re.MULTILINE)
        title = first_h1.group(1).strip() if first_h1 else path.stem.replace("_", " ").title()
        segments = _parse_markdown(content) if suffix != ".txt" else [
            PageSegment(page=None, section="Text", text=content.strip())
        ]
    else:
        raise ValueError(f"Unsupported document extension: {suffix}")

    return RawDocument(doc_id=doc_id, title=title, version=version, segments=segments)


def load_documents_from_dir(docs_dir: Path) -> list[RawDocument]:
    """Load all supported documents from a directory recursively."""
    if not docs_dir.exists():
        return []
    supported = {".pdf", ".md", ".markdown", ".txt"}
    docs: list[RawDocument] = []
    for path in sorted(docs_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in supported:
            docs.append(load_document(path))
    return docs
