import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
import pymupdf

from .contracts import event_adapter
from .domain import Problem


class HttpAgent:
    def __init__(self, url):
        self.url = url

    async def stream(self, context):
        if not self.url:
            raise Problem("agent_not_configured", 503)
        async with (
            httpx.AsyncClient(trust_env=False, timeout=None) as client,
            client.stream(
                "POST", str(self.url), json=context, headers={"Accept": "application/x-ndjson"}
            ) as reply,
        ):
            reply.raise_for_status()
            if reply.headers.get("content-type", "").split(";")[0] != "application/x-ndjson":
                raise Problem("invalid_agent_response")
            buffer = b""
            size = 0
            async for chunk in reply.aiter_bytes(chunk_size=None):
                size += len(chunk)
                if size > 1_000_000:
                    raise Problem("agent_response_too_large")
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if line.strip():
                        yield event_adapter.validate_json(line)
            if buffer.strip():
                yield event_adapter.validate_json(buffer)


class Documents:
    def __init__(self, root: Path):
        self.root = root

    def register(self, path: Path):
        if path.is_symlink() or path.stat().st_size > 64 * 1024 * 1024:
            raise Problem("source_unavailable")
        body = path.read_bytes()
        version = hashlib.sha256(body).hexdigest()
        suffix = ".md" if path.suffix.lower() in (".md", ".markdown") else path.suffix.lower()
        target = self.root / (version + suffix)
        if not target.exists():
            self.root.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=self.root, delete=False) as temp:
                temp.write(body)
            try:
                os.replace(temp.name, target)
            finally:
                Path(temp.name).unlink(missing_ok=True)
        return version

    def read(self, version, page, section):
        suffix = ".pdf" if page else ".txt"
        path = self.root / (version + suffix)
        if section and not path.exists():
            path = self.root / (version + ".md")
        try:
            if path.is_symlink() or path.stat().st_size > 64 * 1024 * 1024:
                raise Problem("source_unavailable", 404)
            body = path.read_bytes()
            if hashlib.sha256(body).hexdigest() != version:
                raise Problem("source_version_mismatch", 409)
            if page:
                if not body.startswith(b"%PDF-"):
                    raise Problem("invalid_pdf")
                return body, "application/pdf"
            if path.suffix == ".md":
                from rag.ingest import _parse_markdown

                for segment in _parse_markdown(body.decode("utf-8-sig")):
                    if segment.section == section:
                        return segment.text.encode(), "text/plain"
            if section == "Text" and path.suffix == ".txt":
                return body, "text/plain"
            for part in ("\n" + body.decode("utf-8")).split("\n## ")[1:]:
                if part.split("\n", 1)[0].strip() == section:
                    return part.encode(), "text/plain"
        except (OSError, UnicodeError):
            pass
        raise Problem("source_unavailable", 404)

    def resolve(self, hit):
        body, _ = self.read(hit.version, hit.page, hit.section)
        if hit.page:
            try:
                # Match rag.ingest._parse_pdf, including ligatures and column order.
                with pymupdf.open(stream=body, filetype="pdf") as document:
                    if hit.page > len(document):
                        raise Problem("invalid_page")
                    text = document[hit.page - 1].get_text("text")
            except (pymupdf.FileDataError, ValueError, IndexError) as exc:
                raise Problem("invalid_pdf") from exc
            excerpt = " ".join(hit.excerpt.split())
            if not excerpt or excerpt not in " ".join(text.split()):
                raise Problem("invalid_excerpt")
        if hit.section and " ".join(hit.excerpt.split()) not in " ".join(body.decode().split()):
            raise Problem("invalid_excerpt")
        return hit.model_dump()
