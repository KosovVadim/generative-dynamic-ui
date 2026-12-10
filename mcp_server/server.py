"""Custom MCP server providing read-only RAG search_docs and get_doc_excerpt tools."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from ai_engine.config import get_settings
from rag.retriever import LocalVectorRetriever


class SearchDocsOutput(BaseModel):
    status: str
    query: str
    results: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None


def create_mcp_server(retriever: LocalVectorRetriever | None = None) -> MCPServer:
    """Create and configure the MCPServer instance."""
    settings = get_settings()
    retriever = retriever or LocalVectorRetriever(settings.rag_index_path)
    if not retriever.chunks and settings.rag_docs_dir.exists():
        retriever.build_from_dir(
            settings.rag_docs_dir,
            chunk_tokens=settings.rag_chunk_tokens,
            overlap_tokens=settings.rag_chunk_overlap,
        )

    mcp = MCPServer("generative-ui-rag")

    @mcp.tool()
    def search_docs(query: str, top_k: int = 5) -> dict[str, Any]:
        """Search project knowledge base documents and return relevant excerpts with citations."""
        cleaned = query.strip()
        if not cleaned:
            return SearchDocsOutput(status="error", query=query, error="Empty query").model_dump()

        bounded_k = max(1, min(top_k, 10))
        hits = retriever.search(cleaned, top_k=bounded_k)
        if not hits:
            return SearchDocsOutput(status="empty", query=cleaned, results=[]).model_dump()

        return SearchDocsOutput(
            status="ok",
            query=cleaned,
            results=[hit.model_dump() for hit in hits],
        ).model_dump()

    @mcp.tool()
    def get_doc_excerpt(doc_id: str, page: int | None = None, section: str | None = None) -> dict[str, Any]:
        """Fetch a confirming excerpt from a specific document page or section."""
        hit = retriever.get_excerpt(doc_id=doc_id, page=page, section=section)
        if hit is None:
            return {"status": "empty", "doc_id": doc_id, "result": None}
        return {"status": "ok", "doc_id": doc_id, "result": hit.model_dump()}

    return mcp


def main() -> None:
    settings = get_settings()
    mcp = create_mcp_server()
    mcp.run(transport="streamable-http", host=settings.mcp_server_host, port=settings.mcp_server_port)


if __name__ == "__main__":
    main()
