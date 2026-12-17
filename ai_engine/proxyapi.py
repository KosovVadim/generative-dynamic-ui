"""ProxyAPI Responses transport. Credentials never leave the configured provider."""
import json
from functools import lru_cache

import httpx

from ai_engine.llm_client import LLMOutputParseError
from ai_engine.streaming import PreviewStream
from ai_engine.schemas import AnalysisResult


@lru_cache(maxsize=1)
def _analyst_schema():
    schema = AnalysisResult.model_json_schema()
    schema["properties"]["interaction"].pop("default", None)
    schema["required"].extend(["interaction", "rag_queries"])
    schema["properties"]["rag_queries"]["description"] = (
        "One concise retrieval query for requested local documents or knowledge base. "
        "Use [] only when no document lookup is needed."
    )
    return schema


class ProxyAPIClient:
    supports_preview = True
    supports_schema = True

    def __init__(self, settings):
        if not settings.proxyapi_api_key:
            raise ValueError("PROXYAPI_API_KEY is required for ProxyAPI")
        self.model = settings.proxyapi_model
        self.client = httpx.AsyncClient(
            headers={"Authorization": "Bearer " + settings.proxyapi_api_key},
            timeout=settings.llm_call_timeout_seconds, trust_env=False, follow_redirects=False,
        )

    async def complete_json(self, role, system_prompt, user_prompt, max_tokens=1500,
                            on_message=None, response_schema=None, preview_builder=None):
        if role == "analyst":
            response_schema = _analyst_schema()
        if not response_schema:
            raise ValueError("Missing response schema")
        body = {
            "model": self.model, "instructions": system_prompt, "input": user_prompt,
            "temperature": 0.2, "reasoning": {"effort": "none"}, "max_output_tokens": max_tokens,
            "text": {"format": {"type": "json_schema", "strict": True,
                                "name": role, "schema": response_schema}},
            "stream": on_message is not None,
        }
        chunks, data = [], {}
        properties = response_schema.get("properties", {})
        opening_only = "opening" in properties and "source" in properties
        preview = PreviewStream(on_message, preview_builder, opening_only=opening_only)
        async with self.client.stream("POST", "https://api.proxyapi.ru/v1/responses", json=body) as response:
            response.raise_for_status()
            if "text/event-stream" in response.headers.get("content-type", ""):
                async for line in response.aiter_lines():
                    if not line.startswith("data:") or line[5:].strip() in {"", "[DONE]"}:
                        continue
                    event = json.loads(line[5:])
                    kind = event.get("type")
                    if kind == "response.output_text.delta":
                        chunks.append(event["delta"])
                        if preview.needs_snapshot(event["delta"]):
                            preview.feed("".join(chunks), event["delta"])
                    elif kind in {"response.completed", "response.incomplete", "response.failed"}:
                        data = event["response"]
                    elif kind == "error":
                        raise RuntimeError("ProxyAPI stream failed")
            else:
                await response.aread()
                data = response.json()
        counts = data.get("usage") or {}
        usage = {
            "input_tokens": counts.get("input_tokens", 0),
            "output_tokens": counts.get("output_tokens", 0),
            "reasoning_tokens": (counts.get("output_tokens_details") or {}).get("reasoning_tokens", 0),
        }
        if data.get("status") != "completed":
            raise LLMOutputParseError("Incomplete response. Return a shorter complete object.", usage)
        # The completed response is authoritative if a stream lost or repeated deltas.
        raw = "".join(
            part["text"] for item in data.get("output", []) if item.get("type") == "message"
            for part in item.get("content", []) if part.get("type") == "output_text"
        ) or "".join(chunks)
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMOutputParseError(f"Malformed JSON for {role}: {exc.msg}", usage) from exc
        if not isinstance(obj, dict):
            raise LLMOutputParseError("Expected a JSON object.", usage)
        return obj, usage
