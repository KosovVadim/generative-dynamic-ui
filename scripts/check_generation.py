"""Run explicit synthetic probes against a selected release. Creates chats and consumes model quota."""
import argparse
import json
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


def probe(client, query):
    session = client.get("/api/session").raise_for_status().json()
    headers = {"X-CSRF-Token": session["csrf"]}
    chat = client.post("/api/chats", json={"title": "Контроль генерации"}, headers=headers).raise_for_status().json()
    start = monotonic()
    turn = client.post("/api/turn", headers=headers, json={
        "chat_id": chat["id"], "revision": chat["revision"], "request_id": str(uuid4()), "message": query,
    }).raise_for_status().json()
    if not turn["events"].startswith("/api/"):
        raise ValueError("Unexpected stream path")
    result = {"outcome": "incomplete", "frames": 0}
    event = ""
    with client.stream("GET", turn["events"]) as stream:
        stream.raise_for_status()
        for line in stream.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            if not line.startswith("data:"):
                continue
            elapsed = round(monotonic() - start, 2)
            if event == "preview":
                result["frames"] += 1
                result.setdefault("first_preview_s", elapsed)
            if event in ("completed", "error"):
                payload = json.loads(line[5:])
                result.update(outcome=event, elapsed_s=elapsed)
                for key in ("trace_id", "code", "validation_layer", "validation_rule", "input_tokens", "output_tokens"):
                    value = payload.get(key, (payload.get("metrics") or {}).get(key))
                    if value is not None:
                        result[key] = value
                break
    saved = client.get("/api/chats/" + chat["id"]).raise_for_status().json()
    canvas = saved.get("canvas") or {}
    result["components"] = [node["component"] for node in canvas.get("components", {}).values()]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("release")
    parser.add_argument("queries", nargs="+", help="Public synthetic queries only. Each query creates a chat.")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    url = urlsplit(origin)
    if url.scheme != "https" or url.username or not url.hostname or url.path or url.query or url.fragment:
        parser.error("Provide an HTTPS origin")
    for query in args.queries:
        with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=150) as client:
            release = client.get("/health").raise_for_status().json()["release"]
            if release != args.release:
                parser.error("Release changed")
            try:
                result = probe(client, query)
            except httpx.HTTPStatusError as exc:
                result = {"outcome": "http_error", "status": exc.response.status_code}
            except (ValueError, KeyError, httpx.HTTPError) as exc:
                result = {"outcome": type(exc).__name__}
            print(json.dumps(dict(release=release, query=query, **result), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
