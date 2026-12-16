"""Fixed MCP providers. Browser authorizes, server holds encrypted credentials."""

import asyncio
import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode

import httpx
import sqlalchemy as sa
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .domain import Problem
from .tables import plugin_access as access

ORIGIN = "https://zamysel-five.vercel.app"
RESOURCE = ORIGIN + "/mcp"
NOTION = "https://mcp.notion.com"
# Public PKCE client registered only for this exact redirect URI.
NOTION_REDIRECT = "https://forma.212-193-164-87.sslip.io/api/plugins/notion/callback"
NOTION_CLIENT = "MMQfsx-p5AMC-_nX"


def cipher(request):
    # The DB stores only the session hash, never the cookie used for this key.
    key = hashlib.sha256(("zamysel:v1:" + request.cookies["forma"]).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


async def notion_post(path, body, headers=None):
    form = path == "/token"
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.post(
                NOTION + path,
                headers=headers,
                **({"data": body} if form else {"json": body}),
            )
            response.raise_for_status()
            if response.status_code in (202, 204) or not response.content:
                return {}
            if "text/event-stream" in response.headers.get("content-type", ""):
                for line in response.text.splitlines():
                    if line.startswith("data:") and line[5:].strip():
                        msg = json.loads(line[5:])
                        if msg.get("id") == body.get("id"):
                            return msg
                raise ValueError()
            result = response.json()
            if (
                path == "/mcp"
                and body.get("method") == "initialize"
                and response.headers.get("mcp-session-id")
            ):
                headers["Mcp-Session-Id"] = response.headers["mcp-session-id"]
            return result
    except (httpx.HTTPError, ValueError):
        raise Problem("notion_unavailable", 502) from None


async def post(path, body, headers=None):
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
            response = await client.post(ORIGIN + path, json=body, headers=headers)
            response.raise_for_status()
            if response.status_code in (202, 204) or not response.content:
                return {}
            if "text/event-stream" in response.headers.get("content-type", ""):
                for line in response.text.splitlines():
                    if line.startswith("data:") and line[5:].strip():
                        return json.loads(line[5:])
                raise ValueError()
            return response.json()
    except (httpx.HTTPError, ValueError):
        raise Problem("provider_unavailable", 502) from None


async def call_tool(token, name, args, *, notion=False):
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/json, text/event-stream",
    }

    async def rpc(method, params, number=None):
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if number is not None:
            msg["id"] = number
        result = await (notion_post if notion else post)("/mcp", msg, headers)
        if number is None:
            return
        if (
            not isinstance(result, dict)
            or result.get("id") != number
            or "result" not in result
        ):
            raise Problem("mcp_failed", 502)
        return result["result"]

    hello = await rpc(
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "Forma", "version": "1"},
        },
        1,
    )
    headers["MCP-Protocol-Version"] = hello["protocolVersion"]
    await rpc("notifications/initialized", {})
    result = await rpc("tools/call", {"name": name, "arguments": args}, 2)
    if notion and not result.get("isError"):
        parts = []
        for entry in result.get("content", []):
            if entry.get("type") != "text":
                continue
            text = entry["text"]
            try:
                value = json.loads(text)
                if isinstance(value, dict) and isinstance(value.get("text"), str):
                    text = value["text"]
            except ValueError:
                pass
            parts.append(text)
        if parts:
            return "\n".join(parts)
    if result.get("isError") or "structuredContent" not in result:
        raise Problem("mcp_failed", 502)
    return result["structuredContent"]


class Exchange(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=20, max_length=64)


class NotionPage(BaseModel):
    page_id: str = Field(pattern=r"^[0-9a-fA-F]{32}$")


def install_integrations(api, db, identity, cfg):
    for provider in ("zamysel", "notion"):
        install_provider(api, db, identity, cfg, provider)


def install_provider(api, db, identity, cfg, provider):
    notion = provider == "notion"
    base = "/api/plugins/" + provider
    callback_path = base + "/callback"
    pending_kind = "pending_notion" if notion else "pending"
    resource = NOTION + "/mcp" if notion else RESOURCE

    async def oauth(path, body):
        return await (notion_post if notion else post)(path, body)

    token_path = "/token" if notion else "/oauth/token"
    user = Depends(identity)
    # Resolve relative redirects against the registered public host, never Host.
    # Legacy VPS proxy rewrites the browser Origin to the upstream IP.
    public = cfg.public_origin or cfg.frontend_origin
    if public.rstrip("/") in {"http://212.193.164.87", "https://212.193.164.87"}:
        public = "https://forma.212-193-164-87.sslip.io"
    redirect = public.rstrip("/") + callback_path
    locks = [asyncio.Lock() for _ in range(64)]

    def owned(owner, kind):
        return sa.and_(access.c.owner == owner, access.c.kind == kind)

    async def store(owner, kind, key, value, ttl):
        async with db.transaction(owner, True) as repo:
            await repo.conn.execute(access.delete().where(owned(owner, kind)))
            await repo.conn.execute(
                access.insert().values(
                    id=key,
                    owner=owner,
                    kind=kind,
                    expires=int(time.time()) + ttl,
                    payload=value,
                )
            )

    @api.post(base + "/start")
    async def start(owner=user):
        client = (
            {"client_id": NOTION_CLIENT}
            if notion and redirect == NOTION_REDIRECT
            else await oauth(
                "/register" if notion else "/oauth/register",
                {
                    "client_name": "Forma",
                    "redirect_uris": [redirect],
                    "token_endpoint_auth_method": "none",
                    "grant_types": ["authorization_code", "refresh_token"],
                },
            )
        )
        verifier = secrets.token_urlsafe(48)
        state = secrets.token_urlsafe(32)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        await store(
            owner,
            pending_kind,
            state,
            {"verifier": verifier, "client": client["client_id"]},
            900,
        )
        return {
            "url": (NOTION + "/authorize?" if notion else ORIGIN + "/oauth/authorize?")
            + urlencode(
                {
                    "client_id": client["client_id"],
                    "redirect_uri": redirect,
                    "response_type": "code",
                    "scope": "default" if notion else "mcp",
                    "resource": resource,
                    "state": state,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                }
            )
        }

    @api.get(callback_path)
    async def callback():
        # A same-origin request from this page retains the Strict session cookie.
        return HTMLResponse(
            """<!doctype html><meta charset=utf-8><title>Forma</title>Подключаем сервис…
<script>
const q=new URLSearchParams(location.search);
history.replaceState(null,"",location.pathname);
(async()=>{
 if(!q.get("code")) throw Error();
 const s=await (await fetch("/api/session")).json();
 const r=await fetch("/api/plugins/PROVIDER/finish",{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":s.csrf},body:JSON.stringify({code:q.get("code"),state:q.get("state")})});
 if(!r.ok) throw Error();
 location.replace("/#PROVIDER-connected");
})().catch(()=>location.replace("/#PROVIDER-failed"));
</script>""".replace("PROVIDER", provider),
            headers={
                "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'"
            },
        )

    @api.post(base + "/finish")
    async def finish(request: Request, body: Exchange, owner=user):
        async with db.transaction(owner, True) as repo:
            pending = await repo.conn.scalar(
                access.delete()
                .where(
                    owned(owner, pending_kind),
                    access.c.id == body.state,
                    access.c.expires > int(time.time()),
                )
                .returning(access.c.payload)
            )
        if not pending:
            raise Problem("expired_connection", 403)
        token = await oauth(
            token_path,
            {
                "grant_type": "authorization_code",
                "code": body.code,
                "code_verifier": pending["verifier"],
                "client_id": pending["client"],
                "redirect_uri": redirect,
                "resource": resource,
            },
        )
        await save_token(owner, request, pending["client"], token)
        return {"ok": True}

    async def save_token(owner, request, client, token):
        value = {
            "client": client,
            "access": token["access_token"],
            "refresh": token.get("refresh_token"),
            "until": time.time() + int(token.get("expires_in", 3600)) - 60,
        }
        await store(
            owner,
            provider,
            secrets.token_hex(16),
            cipher(request).encrypt(json.dumps(value).encode()).decode(),
            30 * 86400,
        )
        return value

    async def credentials(owner, request, disconnect=False):
        async with locks[int(owner[:4], 16) % len(locks)]:
            async with db.transaction(owner) as repo:
                payload = await repo.conn.scalar(
                    sa.select(access.c.payload).where(
                        owned(owner, provider), access.c.expires > int(time.time())
                    )
                )
            if not payload:
                raise Problem("not_connected", 409)
            try:
                value = json.loads(cipher(request).decrypt(payload.encode()))
            except InvalidToken:
                raise Problem("not_connected", 409) from None
            if disconnect:
                if notion:
                    # Local removal must work even if the provider already revoked access.
                    try:
                        await oauth(
                            "/token",
                            {
                                "client_id": value["client"],
                                "token": value["refresh"] or value["access"],
                                "token_type_hint": "refresh_token"
                                if value["refresh"]
                                else "access_token",
                            },
                        )
                    except Problem:
                        pass
                else:
                    await post(
                        "/oauth/revoke",
                        {"client_id": value["client"], "token": value["refresh"]},
                    )
                async with db.transaction(owner, True) as repo:
                    await repo.conn.execute(
                        access.delete().where(
                            access.c.owner == owner,
                            access.c.kind.in_([provider, pending_kind]),
                        )
                    )
            elif value["until"] <= time.time():
                if not value["refresh"]:
                    raise Problem("not_connected", 409)
                token = await oauth(
                    token_path,
                    {
                        "client_id": value["client"],
                        "grant_type": "refresh_token",
                        "refresh_token": value["refresh"],
                        "resource": resource,
                    },
                )
                token.setdefault("refresh_token", value["refresh"])
                value = await save_token(owner, request, value["client"], token)
            return value["access"]

    @api.post(base + "/disconnect")
    async def disconnect(request: Request, owner=user):
        await credentials(owner, request, True)
        return {"ok": True}

    if notion:

        @api.post(base + "/page")
        async def page(request: Request, body: NotionPage, owner=user):
            token = await credentials(owner, request)
            text = await call_tool(
                token, "notion-fetch", {"id": body.page_id}, notion=True
            )
            if not isinstance(text, str):
                raise Problem("mcp_failed", 502)
            return {"text": text[:12000], "truncated": len(text) > 12000}

        return

    @api.get("/api/plugins/zamysel/projects")
    async def projects(request: Request, owner=user):
        data = await call_tool(await credentials(owner, request), "projects_list", {})
        return [{"id": p["id"], "name": p["name"]} for p in data["projects"]]

    @api.get("/api/plugins/zamysel/projects/{project}")
    async def context(project: str, request: Request, owner=user):
        data = await call_tool(
            await credentials(owner, request),
            "document",
            {"projectId": project, "action": "read", "path": "context.md"},
        )
        return {"text": data["body"][:3000], "truncated": len(data["body"]) > 3000}
