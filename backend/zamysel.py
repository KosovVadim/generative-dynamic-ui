"""One fixed MCP provider. Browser authorizes, server holds encrypted credentials."""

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
CALLBACK = "/api/plugins/zamysel/callback"


def cipher(request):
    # The DB stores only the session hash, never the cookie used for this key.
    key = hashlib.sha256(("zamysel:v1:" + request.cookies["forma"]).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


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


async def call_tool(token, name, args):
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/json, text/event-stream",
    }

    async def rpc(method, params, number=None):
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if number is not None:
            msg["id"] = number
        result = await post("/mcp", msg, headers)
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
    if result.get("isError") or "structuredContent" not in result:
        raise Problem("mcp_failed", 502)
    return result["structuredContent"]


class Exchange(BaseModel):
    code: str = Field(min_length=1, max_length=512)
    state: str = Field(min_length=20, max_length=64)


def install_zamysel(api, db, identity, cfg):
    user = Depends(identity)
    # Resolve relative redirects against the registered public host, never Host.
    # Legacy VPS proxy rewrites the browser Origin to the upstream IP.
    public = cfg.public_origin or cfg.frontend_origin
    if public.rstrip("/") in {"http://212.193.164.87", "https://212.193.164.87"}:
        public = "https://forma.212-193-164-87.sslip.io"
    redirect = public.rstrip("/") + CALLBACK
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

    @api.post("/api/plugins/zamysel/start")
    async def start(owner=user):
        client = await post(
            "/oauth/register",
            {
                "client_name": "Forma",
                "redirect_uris": [redirect],
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
            },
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
            "pending",
            state,
            {"verifier": verifier, "client": client["client_id"]},
            900,
        )
        return {
            "url": ORIGIN
            + "/oauth/authorize?"
            + urlencode(
                {
                    "client_id": client["client_id"],
                    "redirect_uri": redirect,
                    "response_type": "code",
                    "scope": "mcp",
                    "resource": RESOURCE,
                    "state": state,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                }
            )
        }

    @api.get(CALLBACK)
    async def callback():
        # A same-origin request from this page retains the Strict session cookie.
        return HTMLResponse(
            """<!doctype html><meta charset=utf-8><title>Forma</title>Подключаем Замысел…
<script>
const q=new URLSearchParams(location.search);
history.replaceState(null,"",location.pathname);
(async()=>{
 if(!q.get("code")) throw Error();
 const s=await (await fetch("/api/session")).json();
 const r=await fetch("/api/plugins/zamysel/finish",{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":s.csrf},body:JSON.stringify({code:q.get("code"),state:q.get("state")})});
 if(!r.ok) throw Error();
 location.replace("/#zamysel-connected");
})().catch(()=>location.replace("/#zamysel-failed"));
</script>""",
            headers={
                "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'"
            },
        )

    @api.post("/api/plugins/zamysel/finish")
    async def finish(request: Request, body: Exchange, owner=user):
        async with db.transaction(owner, True) as repo:
            pending = await repo.conn.scalar(
                access.delete()
                .where(
                    owned(owner, "pending"),
                    access.c.id == body.state,
                    access.c.expires > int(time.time()),
                )
                .returning(access.c.payload)
            )
        if not pending:
            raise Problem("expired_connection", 403)
        token = await post(
            "/oauth/token",
            {
                "grant_type": "authorization_code",
                "code": body.code,
                "code_verifier": pending["verifier"],
                "client_id": pending["client"],
                "redirect_uri": redirect,
                "resource": RESOURCE,
            },
        )
        await save_token(owner, request, pending["client"], token)
        return {"ok": True}

    async def save_token(owner, request, client, token):
        value = {
            "client": client,
            "access": token["access_token"],
            "refresh": token["refresh_token"],
            "until": time.time() + token["expires_in"] - 60,
        }
        await store(
            owner,
            "zamysel",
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
                        owned(owner, "zamysel"), access.c.expires > int(time.time())
                    )
                )
            if not payload:
                raise Problem("not_connected", 409)
            try:
                value = json.loads(cipher(request).decrypt(payload.encode()))
            except InvalidToken:
                raise Problem("not_connected", 409) from None
            if disconnect:
                await post(
                    "/oauth/revoke",
                    {"client_id": value["client"], "token": value["refresh"]},
                )
                async with db.transaction(owner, True) as repo:
                    await repo.conn.execute(
                        access.delete().where(
                            access.c.owner == owner,
                            access.c.kind.in_(["zamysel", "pending"]),
                        )
                    )
            elif value["until"] <= time.time():
                token = await post(
                    "/oauth/token",
                    {
                        "client_id": value["client"],
                        "grant_type": "refresh_token",
                        "refresh_token": value["refresh"],
                        "resource": RESOURCE,
                    },
                )
                value = await save_token(owner, request, value["client"], token)
            return value["access"]

    @api.post("/api/plugins/zamysel/disconnect")
    async def disconnect(request: Request, owner=user):
        await credentials(owner, request, True)
        return {"ok": True}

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
