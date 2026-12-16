import asyncio
import hashlib
import logging
import os
import re
import secrets
import sys
import time
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .adapters import Documents, HttpAgent
from .config import Settings
from .contracts import Cancel, Decision, Edit, FlightClick, Key, NewChat, Proposal, Turn
from .database import Database
from .domain import Problem
from .plugins import install_plugins
from .runs import Runs, log, logger
from .service import Workbench
from .tables import profiles

LIFETIME = 60 * 60 * 24 * 90


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def create_app(settings=None, agent=None):
    cfg = settings or Settings()
    release = os.getenv("FORMA_RELEASE", "")
    db = Database(cfg.database_url)
    work = Workbench(db)
    documents = Documents(cfg.source_dir)
    if agent is None and not cfg.agent_url and cfg.agent_mode == "team":
        from .team_agent import TeamAgent

        agent = TeamAgent(documents, cfg.team_mcp_url)
    runs = Runs(work, agent or HttpAgent(cfg.agent_url), documents, cfg)

    @asynccontextmanager
    async def lifespan(app):
        if not logger.handlers:
            logger.addHandler(logging.StreamHandler(sys.stdout))
        try:
            yield
        finally:
            await runs.close()
            await db.engine.dispose()

    api = FastAPI(title="Generative UI Backend", lifespan=lifespan)
    api.state.db = db
    api.add_middleware(
        CORSMiddleware,
        allow_origins=[cfg.frontend_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["X-CSRF-Token", "Content-Type", "Last-Event-ID"],
    )

    @api.middleware("http")
    async def protect(request: Request, call_next):
        if request.method in ("POST", "PATCH"):
            if request.headers.get("origin") != cfg.frontend_origin and not (
                request.url.path == "/api/mcp" and "origin" not in request.headers
            ):
                return JSONResponse({"error": "invalid_origin"}, 403)
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                return JSONResponse({"error": "json_required"}, 415)
            size = request.headers.get("content-length", "")
            if not size.isdecimal() or len(size) > 7 or int(size) > 1_000_000:
                return JSONResponse({"error": "size_limit"}, 413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store, no-transform" if request.url.path.endswith("/events") else "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @api.exception_handler(Problem)
    async def problem(request, exc):
        return JSONResponse({"error": exc.code}, exc.status)

    @api.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"error": "invalid_request"}, 422)

    @api.exception_handler(SQLAlchemyError)
    async def unavailable(request, exc):
        log(status="error", error_class=type(exc).__name__)
        return JSONResponse({"error": "storage_unavailable"}, 503)

    async def identity(request: Request):
        token = request.cookies.get("forma", "")
        owner = digest(token)
        if not token or not await db.valid(owner):
            raise Problem("session_expired", 401)
        if request.method != "GET" and not secrets.compare_digest(
            request.headers.get("x-csrf-token", "").encode(), digest("csrf:" + token).encode()
        ):
            raise Problem("csrf", 403)
        return owner

    User = Annotated[str, Depends(identity)]
    install_plugins(api, db, identity, cfg)

    @api.get("/health")
    async def health():
        async with db.engine.connect() as conn:
            await conn.execute(select(profiles.c.id).limit(1))
        return {
            "database": "ok",
            "release": release if re.fullmatch(r"[a-f0-9]{40}", release) else None,
            "agent_configured": bool(cfg.agent_url or agent),
            "provider": getattr(getattr(agent, "settings", None), "llm_provider", None),
        }

    @api.get("/api/catalog")
    async def catalog():
        from ai_engine.catalog import get_catalog

        return get_catalog().raw

    @api.get("/api/session")
    async def session(request: Request, response: Response):
        token = request.cookies.get("forma", "")
        if not token or not await db.valid(digest(token)):
            token = secrets.token_urlsafe(32)
            await db.register(digest(token), int(time.time()) + LIFETIME)
            response.set_cookie(
                "forma",
                token,
                max_age=LIFETIME,
                httponly=True,
                secure=cfg.secure_cookie,
                samesite="strict",
            )
        return {"csrf": digest("csrf:" + token)}

    @api.get("/api/chats")
    async def chats(owner: User):
        return await work.list(owner, "chats")

    @api.post("/api/chats", status_code=201)
    async def create(owner: User, body: NewChat):
        return await work.create(owner, body.title)

    @api.get("/api/chats/{chat_id}")
    async def read(owner: User, chat_id: Key):
        return await work.read(owner, chat_id)

    @api.patch("/api/chats/{chat_id}/canvas")
    async def edit(owner: User, chat_id: Key, body: Edit):
        return await work.edit(owner, chat_id, body)

    @api.get("/api/knowledge")
    async def knowledge(owner: User):
        # Expose only labels for bundled guides present in the active document registry.
        guides = {
            "event_budget_guide": "Бюджет мероприятий",
            "flight_tariffs_rules": "Авиатарифы, багаж и пересадки",
            "team_workload_guide": "Нагрузка команды",
        }
        registry = getattr(agent, "originals", {})
        return [label for key, label in guides.items() if key in registry]

    @api.get("/api/memory")
    async def memory(owner: User):
        return await work.list(owner, "memory")

    @api.post("/api/chats/{chat_id}/actions/search_flights")
    async def flight_click(owner: User, chat_id: Key, body: FlightClick):
        from tools.registry import run_flight_search

        return await work.search_flights(owner, chat_id, body, run_flight_search)

    @api.get("/api/actions")
    async def pending_actions(owner: User):
        return await work.list(owner, "actions")

    @api.post("/api/actions", status_code=201)
    async def propose(owner: User, body: Proposal):
        return await work.propose(owner, body)

    @api.post("/api/decision")
    async def decide(owner: User, body: Decision):
        result = await work.decide(owner, body)
        log(operation=result["kind"], status=result["status"])
        if result["kind"] == "delete_chat" and result["status"] == "approve":
            runs.forget_chat(owner, result["target"])
        return result

    @api.post("/api/turn", status_code=202)
    async def turn(owner: User, body: Turn):
        key = await runs.start(owner, body)
        return {"run_id": key, "events": f"/api/runs/{key}/events"}

    @api.get("/api/runs/{run_id}/events")
    async def events(owner: User, run_id: Key, last_event_id: Annotated[int, Header(ge=0)] = 0):
        job = runs.get(owner, run_id)
        return StreamingResponse(
            job.stream(last_event_id),
            media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store, no-transform", "Content-Encoding": "identity"},
        )

    @api.get("/api/runs/{run_id}/preview")
    async def latest_preview(owner: User, run_id: Key, after: int = 0):
        # Some gateways buffer SSE until completion. Only standalone previews
        # can skip intermediate events. Final commits still travel through SSE.
        job = runs.get(owner, run_id)
        for index in range(len(job.events), max(0, after), -1):
            stage, payload = job.events[index - 1]
            if stage == "preview" and payload["a2ui"] and "createSurface" in payload["a2ui"][0]:
                return {"index": index, "a2ui": payload["a2ui"]}
        return Response(status_code=204)

    @api.post("/api/cancel")
    async def cancel(owner: User, body: Cancel):
        runs.cancel(owner, body.run_id)
        return {"status": "cancelled"}

    @api.get("/sources/{chat_id}/{request_id}/{source_id}")
    async def source(owner: User, chat_id: Key, request_id: Key, source_id: Key):
        chat = await work.read(owner, chat_id)
        for turn in chat["history"]:
            if turn["request_id"] == request_id:
                for hit in turn["sources"]:
                    if hit["id"] == source_id and hit.get("kind") != "web":
                        body, mime = await asyncio.to_thread(
                            documents.read, hit["version"], hit["page"], hit["section"]
                        )
                        return Response(body, media_type=mime)
        raise Problem("not_found", 404)

    return api


app = create_app()
