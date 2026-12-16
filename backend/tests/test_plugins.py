import asyncio
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from ai_engine.catalog import get_catalog
from ai_engine.records import RecordSchema
from backend.canvas import apply_messages
from backend.config import Settings
from backend.main import create_app
from backend.service import save_canvas
from backend.tables import metadata


@pytest.fixture
def browser(tmp_path):
    api = create_app(
        Settings(
            _env_file=None,
            agent_mode="http",
            database_url=f"sqlite+aiosqlite:///{tmp_path}/p.sqlite",
            frontend_origin="http://localhost:3000",
        )
    )

    async def init():
        async with api.state.db.engine.begin() as conn:
            await conn.run_sync(metadata.create_all)

    asyncio.run(init())
    with TestClient(api) as client:
        client.headers.update(
            {
                "Origin": "http://localhost:3000",
                "X-CSRF-Token": client.get("/api/session").json()["csrf"],
            }
        )
        yield client


def seed(browser):
    chat = browser.post("/api/chats", json={"title": "Книги"}).json()["id"]
    owner = hashlib.sha256(browser.cookies["forma"].encode()).hexdigest()

    async def save():
        async with browser.app.state.db.transaction(owner, True) as repo:
            schema = RecordSchema(
                fields=[{"key": "book", "label": "Книга", "format": "text"}]
            )
            canvas = apply_messages(
                {}, schema.compile(get_catalog().catalog_id)["messages"]
            )
            await save_canvas(repo, await repo.get("chats", chat), canvas)

    asyncio.run(save())
    return chat


def test_permissions(browser):
    chat = seed(browser)
    assert browser.get("/api/plugins").json()["apps"][0]["id"] == chat

    def rpc(token, method="tools/list", **params):
        return browser.post(
            "/api/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": method, "params": params},
            headers={"Authorization": "Bearer " + token},
        )

    assert rpc("invalid").status_code == 401
    for append in (False, True):
        data = {
            "chat": chat,
            "fingerprint": browser.get("/api/plugins").json()["apps"][0]["fingerprint"],
            "name": "Внешний агент",
            "append": append,
        }
        token = browser.post("/api/plugins/grants", json=data).json()["token"]
        assert (
            rpc(token, "initialize").json()["result"]["serverInfo"]["name"] == "Forma"
        )
        assert len(rpc(token).json()["result"]["tools"]) == 1 + append
        assert (
            "error"
            in rpc(
                token, "tools/call", name="add_record", arguments={"book": 42}
            ).json()
        )
        result = rpc(
            token, "tools/call", name="add_record", arguments={"book": "Дюна"}
        ).json()
        assert ("result" in result) == append
        assert ("Дюна" in rpc(token, "tools/call", name="list_records").text) == append
        inventory = browser.get("/api/plugins").json()
        assert token not in str(inventory)
        key = inventory["grants"][0]["id"]
        original = browser.cookies["forma"]
        browser.cookies.clear()
        other = browser.get("/api/session").json()["csrf"]
        assert not browser.get("/api/plugins").json()["apps"]
        assert (
            browser.post(
                "/api/plugins/grants", json=data, headers={"X-CSRF-Token": other}
            ).status_code
            == 404
        )
        browser.post(
            "/api/plugins/revoke/" + key, json={}, headers={"X-CSRF-Token": other}
        )
        browser.cookies.clear()
        browser.cookies.set("forma", original)
        assert rpc(token).status_code == 200
        assert browser.post("/api/plugins/revoke/" + key, json={}).status_code == 200
        assert rpc(token).status_code == 401


def test_connection(browser, monkeypatch):
    from backend import zamysel

    async def post(path, body, headers=None):
        if path == "/oauth/register":
            return {"client_id": "test"}
        if path == "/oauth/token":
            assert body["code_verifier"]
            return {
                "access_token": "secret",
                "refresh_token": "refresh",
                "expires_in": 3600,
            }
        if path == "/oauth/revoke":
            assert body["token"] == "refresh"
            return {}
        assert headers["Authorization"] == "Bearer secret"
        if body["method"] == "initialize":
            return {"id": 1, "result": {"protocolVersion": "2025-11-25"}}
        if body["method"] == "notifications/initialized":
            return {}
        assert body["params"]["name"] in ("document", "projects_list")
        return {
            "id": 2,
            "result": {
                "structuredContent": {
                    "projects": [{"id": "a", "name": "Проект"}],
                    "body": "Описание",
                }
            },
        }

    monkeypatch.setattr(zamysel, "post", post)
    base = "/api/plugins/zamysel/"
    url = browser.post(base + "start", json={}).json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["code_challenge_method"] == ["S256"]
    assert (
        browser.post(
            base + "finish", json={"state": "x" * 32, "code": "abc"}
        ).status_code
        == 403
    )
    args = {"state": q["state"][0], "code": "abc"}
    assert browser.post(base + "finish", json=args).status_code == 200
    assert browser.post(base + "finish", json=args).status_code == 403
    assert browser.get(base + "projects").json()[0]["id"] == "a"
    assert browser.get(base + "projects/a").json()["text"] == "Описание"
    assert browser.post(base + "disconnect", json={}).status_code == 200
    assert browser.get(base + "projects").status_code == 409


def test_external_client(browser):
    import httpx2
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    chat = seed(browser)
    token = browser.post(
        "/api/plugins/grants",
        json={
            "chat": chat,
            "fingerprint": browser.get("/api/plugins").json()["apps"][0]["fingerprint"],
            "name": "SDK",
            "append": True,
        },
    ).json()["token"]

    async def external():
        async with (
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=browser.app),
                headers={"Authorization": "Bearer " + token},
            ) as http,
            streamable_http_client(
                "https://forma.test/api/mcp", http_client=http
            ) as streams,
            ClientSession(streams[0], streams[1]) as agent,
        ):
            await agent.initialize()
            assert len((await agent.list_tools()).tools) == 2
            await agent.call_tool("add_record", {"book": "Solaris"})
            assert (
                "Solaris" in (await agent.call_tool("list_records", {})).content[0].text
            )

    asyncio.run(external())
    assert (
        browser.get("/api/chats/" + chat).json()["canvas"]["state"]["user"]["records"][
            0
        ]["book"]
        == "Solaris"
    )


@pytest.mark.parametrize("kind", ["Kanban", "SortableList"])
def test_lists(kind):
    from backend.plugins import inspect

    canvas = {
        "surfaceId": "board",
        "components": {
            "root": {"id": "root", "component": kind, "items": {"@path": "/user/items"}}
        },
        "state": {
            "user": {"items": [{"title": "Test", "private": "hidden", "stage": "new"}]}
        },
    }
    fields, _, write, stamp = inspect(canvas)
    assert not write and [f["key"] for f in fields] == ["title", "stage"]
    canvas["state"]["user"]["items"][0]["status"] = "busy"
    assert stamp != inspect(canvas)[3]
    canvas["components"]["root"]["items"]["@path"] = "/private/items"
    assert inspect(canvas) is None


def test_notion_isolated(browser, monkeypatch):
    import base64

    from backend import zamysel

    base = "/api/plugins/notion/"

    async def provider(path, body, headers=None):
        if path == "/register":
            return {"client_id": "notion-client"}
        if path == "/token":
            if "token" in body:
                return {}
            assert body["client_id"] == "notion-client"
            assert (
                base64.urlsafe_b64encode(
                    hashlib.sha256(body["code_verifier"].encode()).digest()
                )
                .decode()
                .rstrip("=")
                == query["code_challenge"][0]
            )
            return {
                "access_token": "private",
                "refresh_token": "private2",
                "expires_in": 3600,
            }
        assert headers["Authorization"] == "Bearer private"
        if body["method"] == "initialize":
            return {"id": 1, "result": {"protocolVersion": "2025-11-25"}}
        if body["method"] == "notifications/initialized":
            return {}
        assert body["params"] == {"name": "notion-fetch", "arguments": {"id": "a" * 32}}
        return {
            "id": 2,
            "result": {"content": [{"type": "text", "text": '{"text":"Заметка"}'}]},
        }

    monkeypatch.setattr(zamysel, "notion_post", provider)
    target = urlparse(browser.post(base + "start", json={}).json()["url"])
    assert target.hostname == "mcp.notion.com"
    query = parse_qs(target.query)
    args = {"state": query["state"][0], "code": "code"}
    assert browser.post("/api/plugins/zamysel/finish", json=args).status_code == 403
    assert browser.post(base + "finish", json=args).status_code == 200
    assert browser.post(base + "finish", json=args).status_code == 403
    assert browser.get("/api/plugins").json()["notion"]
    assert not browser.get("/api/plugins").json()["connected"]
    assert (
        browser.post(
            base + "page", json={"page_id": "https://invalid.example"}
        ).status_code
        == 422
    )
    assert (
        browser.post(base + "page", json={"page_id": "a" * 32}).json()["text"]
        == "Заметка"
    )
    assert browser.post(base + "disconnect", json={}).status_code == 200
    assert not browser.get("/api/plugins").json()["notion"]
