import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass, field

import httpx
from pydantic import ValidationError

from ai_engine.byok_transport import parse_base_url
from shared.generation_limits import INPUT_TOKENS, OUTPUT_TOKENS

from .canvas import VERSION, apply_messages
from .contracts import Failure, Preview, Result, Search, Stage, TeamResult, Usage
from .domain import Budget, Problem, needs_consent
from .ports import Agent, Sources
from .service import Workbench, uid

logger = logging.getLogger("forma")
logger.setLevel(logging.INFO)


def log(**fields):
    logger.info(json.dumps(dict(time=int(time.time()), **fields), ensure_ascii=False))


@dataclass
class Run:
    owner: str
    chat_id: str
    request_id: str
    fingerprint: bytes
    id: str = field(default_factory=uid)
    events: list = field(default_factory=list)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    finished: float | None = None
    committing: bool = False
    validation_rule: str | None = None

    def emit(self, name, **payload):
        if self.finished is not None:
            return
        if name in ("completed", "error", "cancelled"):
            self.finished = time.monotonic()
        self.events.append((name, payload))
        self.wake.set()

    async def stream(self, index):
        while True:
            while index < len(self.events):
                name, data = self.events[index]
                index += 1
                yield f"id: {index}\nevent: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            if self.finished is not None:
                return
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), 5)
            except TimeoutError:
                yield ": keepalive\n\n"


class Runs:
    """One event loop per deployment. Durable results are stored in chat history."""

    def __init__(self, work: Workbench, agent: Agent, documents: Sources, settings):
        self.work = work
        self.agent = agent
        self.documents = documents
        self.settings = settings
        self.jobs = {}

    def prune(self):
        cutoff = time.monotonic() - 600
        self.jobs = {k: r for k, r in self.jobs.items() if not r.finished or r.finished > cutoff}

    def get(self, owner, key):
        self.prune()
        run = self.jobs.get(key)
        if not run or run.owner != owner:
            raise Problem("not_found", 404)
        return run

    async def start(self, owner, turn):
        byok = turn.byok
        if byok and getattr(self.agent, "supports_byok", False) is not True:
            raise Problem("byok_unavailable")
        if byok:
            try:
                parse_base_url(byok.base_url)
            except (ValueError, httpx.InvalidURL):
                raise Problem("byok_endpoint_not_allowed") from None
        self.prune()
        fingerprint = hashlib.sha256(turn.model_dump_json().encode()).digest()
        if byok:
            fingerprint = hashlib.sha256(
                fingerprint + byok.model_dump_json().encode() + b"\0" + byok.api_key.get_secret_value().encode()
            ).digest()
        for job in self.jobs.values():
            if (job.owner, job.chat_id, job.request_id) == (owner, turn.chat_id, turn.request_id):
                if job.fingerprint != fingerprint:
                    raise Problem("request_id_reused", 409)
                return job.id
        if len(self.jobs) >= 512 or sum(j.finished is None for j in self.jobs.values()) >= 32:
            raise Problem("busy", 429)
        run = Run(owner, turn.chat_id, turn.request_id, fingerprint)
        self.jobs[run.id] = run
        try:
            context = await self.work.context(owner, turn)
            if byok:
                context["byok"] = byok
                turn = turn.model_copy(update={"byok": None})
        except BaseException:
            self.jobs.pop(run.id, None)
            run.emit("error", code="invalid_request")
            raise
        if run.finished is None:
            run.emit("started", run_id=run.id)
            run.task = asyncio.create_task(self.execute(run, turn, context))
        return run.id

    def cancel(self, owner, key):
        run = self.get(owner, key)
        if run.committing or run.finished:
            raise Problem("already_finished", 409)
        run.emit("cancelled")
        if run.task:
            run.task.cancel()
        log(trace_id=key, status="cancelled")

    def forget_chat(self, owner, chat_id):
        for job in list(self.jobs.values()):
            if job.owner == owner and job.chat_id == chat_id:
                if not job.finished and not job.committing:
                    self.cancel(owner, job.id)
                self.jobs.pop(job.id, None)

    async def close(self):
        tasks = [r.task for r in self.jobs.values() if r.task and not r.task.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def collect(self, run, context, budget):
        hits = None
        result = None
        count = 0
        frames = 0
        preview = context["canvas"]
        partial = []
        async for event in self.agent.stream(context):
            if isinstance(event, Preview) and event.provisional:
                frames += 1
            else:
                count += 1
            if count > 32 or frames > 32 or result is not None:
                raise Problem("invalid_agent_response")
            if isinstance(event, Failure):
                run.validation_rule = event.validation_rule
                raise Problem(event.code, detail=event.validation_layer)
            if isinstance(event, Stage):
                run.emit(event.name)
            elif isinstance(event, Usage):
                log(trace_id=run.id, **event.model_dump())
                if event.model == "mock":
                    budget.demo = True
                budget.add(event.stage, event.input_tokens, event.output_tokens)
            elif isinstance(event, Preview):
                if event.provisional:
                    # An invalid preview must not interrupt the final generation.
                    try:
                        snapshot = apply_messages(context["canvas"], event.a2ui)
                    except Problem:
                        continue
                    if snapshot.get("components") and not needs_consent(context["canvas"], snapshot):
                        run.emit("preview", a2ui=event.a2ui, base_revision=context["revision"])
                    continue
                updated = apply_messages(preview, event.a2ui)
                if needs_consent(preview, updated) or len(partial) + len(event.a2ui) > 64:
                    raise Problem("invalid_preview")
                partial.extend(event.a2ui)
                preview = updated
                run.emit("preview", a2ui=event.a2ui, base_revision=context["revision"])
            elif isinstance(event, Search):
                if hits is not None or len({h.id for h in event.hits}) != len(event.hits):
                    raise Problem("invalid_retrieval")
                hits = {h.id: h for h in event.hits}
            elif isinstance(event, Result):
                result = event
        if result is None:
            raise Problem("missing_result")
        if result.clarification:
            if partial:
                raise Problem("invalid_agent_response")
            return result, []
        if isinstance(result, TeamResult) and result.web_report is not None:
            pages = {page.id: page for page in result.web_sources}
            sources = []
            for finding in result.web_report.findings:
                page = pages[finding.source_id]
                sources.append({"id": page.id, "kind": "web", "title": page.title,
                                "url": page.url, "excerpt": page.excerpt})
            return result, sources
        if hits == {} and not result.keep_canvas_on_empty_search:
            return Result(type="result", answer="В источниках нет данных по этому запросу."), []
        if hits is not None and not result.citations and result.keep_canvas_on_empty_search:
            result.answer += " В источниках нет подтверждения для этого ответа."
        if len(partial) + len(result.a2ui) > 64:
            raise Problem("invalid_ui")
        result.a2ui = partial + result.a2ui
        if any(key not in (hits or {}) for key in result.citations) or (
            hits and not result.citations and not result.keep_canvas_on_empty_search
        ):
            raise Problem("invalid_citation")
        sources = []
        for key in dict.fromkeys(result.citations):
            source = await asyncio.to_thread(self.documents.resolve, hits[key])
            url = f"/sources/{run.chat_id}/{run.request_id}/{key}"
            source["url"] = url + (f"#page={source['page']}" if source["page"] else "")
            sources.append(source)
        return result, sources

    def metrics(self, run, budget, start):
        known = budget.known and budget.calls > 0
        cost = None
        cfg = self.settings
        if (
            known
            and cfg.input_per_million is not None
            and cfg.output_per_million is not None
            and cfg.currency
        ):
            cost = (
                budget.inputs * cfg.input_per_million + budget.outputs * cfg.output_per_million
            ) / 1_000_000
        return {
            "trace_id": run.id,
            "ms": round((time.monotonic() - start) * 1000),
            "input_tokens": budget.inputs if known else None,
            "output_tokens": budget.outputs if known else None,
            "estimated_cost": 0.0 if budget.demo else cost,
            "currency": (cfg.currency or "USD")
            if budget.demo
            else (cfg.currency if cost is not None else None),
        }

    async def execute(self, run, turn, context):
        start = time.monotonic()
        log(
            trace_id=run.id,
            status="started",
            schema=getattr(self.agent, "protocol_version", VERSION),
        )
        cfg = getattr(self.agent, "settings", None)
        use_schema = not context.get("byok") and getattr(cfg, "llm_provider", None) == "proxyapi"
        budget = Budget(input_limit=cfg.max_input_tokens if use_schema else INPUT_TOKENS)
        validation_layer = None
        try:
            context.update(
                profile_id=hashlib.sha256(("agent:" + run.owner).encode()).hexdigest(),
                trace_id=run.id,
                limits={
                    "seconds": self.settings.turn_seconds,
                    "calls": 3,
                    "searches": 1,
                    "input_tokens": budget.input_limit,
                    "output_tokens": OUTPUT_TOKENS,
                },
            )
            async with asyncio.timeout(self.settings.turn_seconds):
                result, sources = await self.collect(run, context, budget)
                metrics = self.metrics(run, budget, start)
                run.committing = True
                response = await self.work.finish(
                    run.owner, turn, result, sources, metrics,
                    after_clarification=result.continues_clarification if isinstance(result, TeamResult)
                    else bool(context.get("previous_clarification")),
                )
            for message in response.pop("a2ui", []):
                run.emit("a2ui", message=message)
            if sources and "sources" in response:
                run.emit("sources", sources=sources)
            if "action" in response:
                run.emit("confirmation_required", action=response.pop("action"))
            run.emit("completed", metrics=metrics, **response)
            log(status="completed", **metrics)
            return
        except Problem as exc:
            code = exc.code
            if code == "invalid_ui":
                validation_layer = exc.detail if exc.detail in {"model_json", "schema", "canvas"} else "canvas"
        except (TimeoutError, httpx.TimeoutException):
            code = "timeout"
        except httpx.HTTPError:
            code = "agent_unavailable"
        except (ValidationError, ValueError, RecursionError):
            code = "invalid_agent_response"
        except Exception as exc:  # noqa: BLE001 - close the SSE stream without leaking upstream data
            log(trace_id=run.id, error_class=type(exc).__name__)
            code = "internal_error"
        diagnostics = {"validation_layer": validation_layer, "trace_id": run.id} if validation_layer else {}
        if validation_layer and run.validation_rule:
            diagnostics["validation_rule"] = run.validation_rule
        run.emit("error", code=code, **diagnostics)
        log(status="error", code=code, validation_layer=validation_layer, **self.metrics(run, budget, start))
