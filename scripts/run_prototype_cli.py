"""Standalone CLI runner for indexing RAG docs, testing Agent Loop, and previewing A2UI 1.0."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_engine.agent_loop import run_agent_loop
from ai_engine.config import get_settings
from ai_engine.schemas import AgentRequest
from rag.retriever import LocalVectorRetriever
from scripts.preview_a2ui import write_and_open_preview


async def _run_query(query: str, out_json: Path | None = None, open_html: bool = False) -> int:
    settings = get_settings()
    req = AgentRequest(session_id="cli-session", user_id="maxim", query=query)
    print(f"[Provider: {settings.llm_provider} | RAG: {settings.rag_backend}] Query: {query}\n")

    had_error = False
    spec_payload: dict | None = None
    usage_payload: dict | None = None

    async for event in run_agent_loop(req, settings=settings):
        if event.type == "status":
            print(f"-> status: {event.payload}")
        elif event.type == "analysis":
            print(f"-> analysis domain={event.payload.get('domain')} intent={event.payload.get('intent')}")
        elif event.type == "sources":
            srcs = event.payload.get("sources", [])
            print(f"-> sources ({len(srcs)}): {[s['source_id'] for s in srcs]}")
        elif event.type == "a2ui_spec":
            spec_payload = event.payload
            print("\n=== Generated A2UI Spec ===")
            print(json.dumps(event.payload, ensure_ascii=False, indent=2))
        elif event.type == "web_result":
            print("\n=== Web search ===")
            print(json.dumps(event.payload, ensure_ascii=False, indent=2))
        elif event.type == "usage":
            usage_payload = event.payload
            print(f"\n-> usage: {event.payload}")
        elif event.type == "error":
            had_error = True
            print(f"!! ERROR: {event.payload}", file=sys.stderr)

    if spec_payload is not None:
        if out_json is not None:
            out_json.parent.mkdir(parents=True, exist_ok=True)
            out_json.write_text(json.dumps(spec_payload.get("messages", []), ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"-> Saved A2UI messages to {out_json}")
        if open_html:
            html_path = write_and_open_preview(spec_payload, usage_payload=usage_payload, open_browser=True)
            print(f"-> Opened HTML preview: {html_path}")

    return 1 if had_error else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Generative Dynamic UI AI Prototype CLI")
    parser.add_argument("--ingest", action="store_true", help="Rebuild local RAG vector index from data/docs")
    parser.add_argument("--query", type=str, help="Run a query through the Agent Loop")
    parser.add_argument("--out", type=Path, help="Save generated A2UI 1.0 messages array to a JSON file")
    parser.add_argument("--html", action="store_true", help="Generate and open an interactive HTML preview in browser")
    args = parser.parse_args()

    settings = get_settings()
    if args.ingest:
        retriever = LocalVectorRetriever(Path(settings.rag_index_path))
        count = retriever.build_from_dir(
            Path(settings.rag_docs_dir),
            chunk_tokens=settings.rag_chunk_tokens,
            overlap_tokens=settings.rag_chunk_overlap,
        )
        print(f"Indexed {count} chunks into {settings.rag_index_path}")
        if not args.query:
            return 0

    if args.query:
        return asyncio.run(_run_query(args.query, out_json=args.out, open_html=args.html))

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
