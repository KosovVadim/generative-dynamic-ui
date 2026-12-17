import secrets
import time

from .canvas import apply_messages, check_state
from .contracts import Proposal, TeamResult, Turn
from .domain import Problem, bounded, check_revision
from .ports import Repository, Storage


def uid():
    return secrets.token_hex(16)


async def pending(repo: Repository, kind, target, revision, payload):
    action = {
        "id": uid(),
        "kind": kind,
        "target": target,
        "revision": revision,
        "payload": payload,
        "expires": int(time.time()) + 600,
        "status": "pending",
    }
    await repo.add("actions", action)
    return action


async def save_canvas(repo, chat, canvas, entry=None):
    revision = chat["revision"] + 1
    changes = {"canvas": canvas, "revision": revision, "updated": int(time.time() * 1000)}
    if entry:
        await repo.append(chat["id"], revision, entry)
    await repo.change("chats", chat["id"], changes)
    return revision


class Workbench:
    def __init__(self, storage: Storage):
        self.storage = storage

    async def create(self, owner, title):
        chat = {
            "id": uid(),
            "title": title,
            "canvas": {},
            "revision": 0,
            "updated": int(time.time() * 1000),
        }
        async with self.storage.transaction(owner, True) as repo:
            await repo.add("chats", chat)
        return chat

    async def list(self, owner, collection):
        async with self.storage.transaction(owner) as repo:
            return await repo.list(collection)

    async def read(self, owner, key):
        async with self.storage.transaction(owner) as repo:
            chat = await repo.get("chats", key)
            chat["history"] = [
                {name: value for name, value in entry.items() if name != "clarification_state"}
                for entry in await repo.history(key)
            ]
            return chat

    async def edit(self, owner, key, edit):
        async with self.storage.transaction(owner, True) as repo:
            chat = await repo.get("chats", key)
            check_revision(chat, edit.revision)
            canvas = chat["canvas"]
            if not canvas:
                raise Problem("empty_canvas", 409)
            check_state(edit.state, json_pointer=canvas.get("version") == "1.0")
            if canvas.get("version") == "1.0" and any(k in ("fixed", "server") for k in edit.state):
                raise Problem("read_only_state", 403)
            canvas["state"].update(edit.state)
            revision = await save_canvas(repo, chat, bounded(canvas))
            return {"revision": revision}

    async def search_flights(self, owner, key, command, search):
        async with self.storage.transaction(owner) as repo:
            chat = await repo.get("chats", key)
            check_revision(chat, command.revision)
            canvas = chat["canvas"]
            button = canvas.get("components", {}).get(command.component_id, {})
            event = button.get("action", {}).get("event", {})
            if button.get("component") != "Button" or event.get("name") != "search_flights":
                raise Problem("unsupported_action", 422)
            params = canvas["state"].get("server", {}).get("flightParams", {})
        result = await search(
            {**params, "depart_date": command.date, "params_version": command.revision}
        )
        if result["status"] != "ok":
            return {"revision": command.revision, "tool": result}
        offers = [
            {**row, "title": f"[ДЕМО] {row['airline']} · {row['origin']} — {row['destination']}"}
            for row in result["options"]
        ]
        messages = [
            {
                "version": "1.0",
                "updateDataModel": {"surfaceId": canvas["surfaceId"], "path": path, "value": value},
            }
            for path, value in (("/user/date", command.date), ("/server/offers", offers))
        ]
        async with self.storage.transaction(owner, True) as repo:
            latest = await repo.get("chats", key)
            check_revision(latest, command.revision)
            updated = apply_messages(latest["canvas"], messages)
            revision = await save_canvas(repo, latest, updated)
        return {"revision": revision, "a2ui": messages, "is_demo": True}

    async def propose(self, owner, command: Proposal):
        async with self.storage.transaction(owner, True) as repo:
            target = command.target or uid()
            payload = {}
            if command.target:
                collection = "memory" if command.kind.endswith("memory") else "chats"
                row = await repo.get(collection, target)
                check_revision(row, command.revision)
                payload["previous"] = row.get("value", row.get("title"))
            if command.kind == "save_memory":
                payload.update(value=command.value, category=command.category)
            return await pending(repo, command.kind, target, command.revision, payload)

    async def decide(self, owner, decision):
        async with self.storage.transaction(owner, True) as repo:
            action = await repo.get("actions", decision.id)
            if action["expires"] <= time.time():
                raise Problem("expired", 409)
            if action["status"] != "pending":
                if action["status"] != decision.choice:
                    raise Problem("already_decided", 409)
                return action["payload"]
            result = {"status": decision.choice, "kind": action["kind"], "target": action["target"]}
            # Mark within the same transaction so deleting a target clears only other proposals.
            await repo.change("actions", decision.id, {"status": decision.choice, "payload": {}})
            if decision.choice == "approve":
                result["revision"] = await self.apply(repo, action)
            await repo.change("actions", decision.id, {"payload": result})
            return result

    @staticmethod
    async def apply(repo, action):
        kind, target, rev, data = (action[k] for k in ("kind", "target", "revision", "payload"))
        if kind == "save_memory" and rev == 0:
            if len(await repo.list("memory")) >= 64:
                raise Problem("memory_limit")
            await repo.add(
                "memory",
                {"id": target, "revision": 1, "value": data["value"], "category": data["category"]},
            )
            return 1
        collection = "memory" if kind.endswith("memory") else "chats"
        row = await repo.get(collection, target)
        check_revision(row, rev)
        if kind in ("delete_chat", "delete_memory"):
            await repo.remove(collection, target)
            return None
        if kind == "save_memory":
            await repo.change(
                "memory",
                target,
                {"value": data["value"], "category": data["category"], "revision": rev + 1},
            )
            return rev + 1
        if kind == "clear_canvas":
            return await save_canvas(repo, row, {})
        if kind == "replace_canvas":
            return await save_canvas(repo, row, data["canvas"], data["entry"])
        raise Problem("unknown_operation")

    async def context(self, owner, turn: Turn):
        async with self.storage.transaction(owner) as repo:
            chat = await repo.get("chats", turn.chat_id)
            if await repo.has_request(turn.chat_id, turn.request_id):
                raise Problem("duplicate_request", 409)
            check_revision(chat, turn.revision)
            history = await repo.history(turn.chat_id, 6)
            context = {
                "message": turn.message,
                "chat_id": turn.chat_id,
                "request_id": turn.request_id,
                "revision": turn.revision,
                "history": [{"message": h["message"], "answer": h["answer"]} for h in history],
                "preferences": [
                    {"category": p["category"], "value": p["value"]}
                    for p in await repo.list("memory")
                    if turn.use_memory or p["category"] == "instructions"
                ],
                "canvas": chat["canvas"],
            }
            if turn.display:
                context["display"] = turn.display.model_dump()
            if not turn.use_documents:
                context["use_documents"] = False
            if history and history[-1].get("clarification"):
                latest = history[-1]
                context["previous_clarification"] = latest["clarification"]
                if "clarification_state" in latest:
                    context["clarification_state"] = latest["clarification_state"]
            return context

    async def finish(self, owner, turn, result, sources, metrics):
        async with self.storage.transaction(owner, True) as repo:
            chat = await repo.get("chats", turn.chat_id)
            check_revision(chat, turn.revision)
            canvas = apply_messages(chat["canvas"], result.a2ui)
            entry = {
                "request_id": turn.request_id,
                "message": turn.message,
                "answer": result.answer,
                "sources": sources,
                "metrics": metrics,
                "created": int(time.time()),
            }
            if result.a2ui and turn.display:
                entry["layout"] = turn.display.layout
            if result.clarification:
                entry["clarification"] = result.clarification.model_dump()
                if isinstance(result, TeamResult) and result.clarification_state:
                    entry["questions_left"] = len(result.clarification_state.missing_fields)
                    entry["clarification_state"] = bounded(result.clarification_state.model_dump(mode="json"))
            if isinstance(result, TeamResult) and result.web_report is not None:
                entry["web_report"] = result.web_report.model_dump()
            if chat["canvas"] and not canvas:
                if result.memory:
                    raise Problem("multiple_actions")
                proposal = await pending(
                    repo,
                    "replace_canvas",
                    chat["id"],
                    turn.revision,
                    {"canvas": canvas, "entry": entry},
                )
                return {"action": proposal, "revision": turn.revision}
            revision = await save_canvas(repo, chat, canvas, entry)
            response = {
                "revision": revision,
                "answer": result.answer,
                "sources": sources,
                "a2ui": result.a2ui,
            }
            if "layout" in entry:
                response["layout"] = entry["layout"]
            if result.clarification:
                response["clarification"] = entry["clarification"]
                if "questions_left" in entry:
                    response["questions_left"] = entry["questions_left"]
            if "web_report" in entry:
                response["web_report"] = entry["web_report"]
            if result.memory:
                response["action"] = await pending(
                    repo, "save_memory", uid(), 0, {"value": result.memory, "category": "general"}
                )
            return response
