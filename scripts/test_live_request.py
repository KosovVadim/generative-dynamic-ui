"""Exercise the configured live model through FastAPI and verify the saved A2UI canvas.

Run from the repository root with: python -m scripts.test_live_request
Requires backend development dependencies and an AI STAR key in the local settings.
"""

import argparse
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine

from ai_engine.config import AISettings
from backend.config import Settings
from backend.main import create_app
from backend.tables import metadata

DEFAULT_QUERY = "Привет, помоги спланировать день рождения в Томске"
VENUE_QUERY = "Привет! Дай мне интерфейс, чтобы я мог выбрать место для празднования моего дня рождения"


async def init_database(url: str) -> None:
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(metadata.create_all)
    finally:
        await engine.dispose()


def sse_events(body: str) -> list[dict]:
    events = []
    for frame in body.split("\n\n"):
        lines = frame.splitlines()
        name = next((line[7:] for line in lines if line.startswith("event: ")), None)
        if name:
            data = "\n".join(line[6:] for line in lines if line.startswith("data: "))
            events.append({"type": name, "data": json.loads(data)})
    return events


def has_birthday_controls(canvas: dict) -> bool:
    nodes = canvas.get("components", {})
    picker = nodes.get("format", {})
    program = nodes.get("program", {}).get("rows", {})
    estimate = nodes.get("estimate", {})
    total = nodes.get("total", {}).get("value", {})
    if not isinstance(program, dict) or not isinstance(total, dict):
        return False
    total_value = total.get("args", {}).get("value", {})
    if not isinstance(total_value, dict):
        return False
    return (
        isinstance(picker.get("options"), list)
        and len(picker["options"]) >= 2
        and picker.get("value") == program.get("args", {}).get("value")
        and estimate.get("rows") == total_value.get("args", {}).get("items") == {"@path": "/user/costs"}
        and bool(canvas.get("state", {}).get("user", {}).get("costs"))
    )


def has_venue_controls(canvas: dict) -> bool:
    if canvas.get("surfaceId") != "event_venue":
        return False
    nodes = canvas["components"]
    options = nodes["venue"]["options"]
    rows = nodes["checklist"]["rows"]
    return (
        len(options) >= 2
        and len(nodes["comparison"]["rows"]) == len(options)
        and nodes["venue"]["value"] == rows["args"]["value"] == {"@path": "/user/venue"}
        and {option["id"] for option in options} == {row["venue"] for row in canvas["state"]["fixed"]["checks"]}
    )


def run_request(client: TestClient, origin: str, query: str) -> dict:
    session = client.get("/api/session").raise_for_status().json()
    headers = {"Origin": origin, "X-CSRF-Token": session["csrf"]}
    chat_id = client.post(
        "/api/chats", headers=headers, json={"title": "Живой тест генерации A2UI"}
    ).raise_for_status().json()["id"]
    run = client.post(
        "/api/turn",
        headers=headers,
        json={"chat_id": chat_id, "revision": 0, "request_id": uuid4().hex, "message": query},
    ).raise_for_status().json()
    events = sse_events(client.get(run["events"]).raise_for_status().text)
    saved = client.get(f"/api/chats/{chat_id}").raise_for_status().json()
    canvas = saved.get("canvas") or {}
    terminal = events[-1] if events else {}
    completed = terminal.get("type") == "completed"
    persisted = saved["revision"] > 0 and bool(canvas.get("components"))
    controls_ok = True
    if query == DEFAULT_QUERY:
        controls_ok = has_birthday_controls(canvas)
    elif query == VENUE_QUERY:
        controls_ok = has_venue_controls(canvas)
    return {"ok": completed and persisted and controls_ok, "controls_ok": controls_ok, "events": events, "chat": saved}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", default=DEFAULT_QUERY)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--out", type=Path, help="Write SSE events and saved canvases as UTF-8 JSON")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least one")

    ai = AISettings()
    if ai.llm_provider != "aistar" or not ai.ai_star_api_key:
        parser.error("Set LLM_PROVIDER=aistar and configure AI_STAR_API_KEY before running")

    results = []
    with TemporaryDirectory(prefix="a2ui-live-request-") as directory:
        target = Path(directory)
        cfg = Settings(
            database_url=f"sqlite+aiosqlite:///{(target / 'test.sqlite').as_posix()}",
            source_dir=target / "sources",
            secure_cookie=False,
            agent_url=None,
            agent_mode="team",
        )
        asyncio.run(init_database(cfg.database_url))
        with TestClient(create_app(cfg)) as client:
            for attempt in range(1, args.runs + 1):
                result = run_request(client, cfg.frontend_origin, args.query)
                results.append(result)
                canvas = result["chat"].get("canvas") or {}
                events = result["events"]
                terminal = events[-1] if events else {}
                status = terminal.get("data", {}).get("code") or terminal.get("type", "missing_event")
                if status == "completed" and not result["ok"]:
                    status = "incomplete_canvas"
                print(
                    f"{attempt}/{args.runs}: {status}, revision={result['chat']['revision']}, "
                    f"components={len(canvas.get('components', {}))}",
                    flush=True,
                )

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps({"query": args.query, "model": ai.ai_star_model, "runs": results}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return 0 if all(result["ok"] for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
