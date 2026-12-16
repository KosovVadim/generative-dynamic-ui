"""Rules independent of transport, persistence and the agent implementation."""

import json
from dataclasses import dataclass
from typing import Any

from shared.generation_limits import INPUT_TOKENS, OUTPUT_TOKENS


class Problem(Exception):
    def __init__(self, code: str, status: int = 422, *, detail: str | None = None):
        self.detail = detail
        self.code = code
        self.status = status
        super().__init__(code)


def check_revision(record, expected):
    if record["revision"] != expected:
        raise Problem("revision_conflict", 409)


def bounded(value: Any, limit=512_000):
    try:
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, RecursionError, UnicodeError, TypeError):
        raise Problem("invalid_json") from None
    if len(raw) > limit:
        raise Problem("size_limit", 413)
    return value


def preserves(old, new):
    if isinstance(old, dict):
        return isinstance(new, dict) and all(
            key in new and preserves(value, new[key]) for key, value in old.items()
        )
    if isinstance(old, list):
        return (
            isinstance(new, list)
            and len(old) <= len(new)
            and all(preserves(a, b) for a, b in zip(old, new))
        )
    return type(old) is type(new) and old == new


def needs_consent(before, after, *, after_clarification=False):
    if preserves(before, after):
        return False

    old_nodes = before.get("components", {})
    new_nodes = after.get("components", {})
    additions = new_nodes.keys() - old_nodes.keys()
    if not additions and not after_clarification:
        return True

    comparable = dict(new_nodes)
    for key in old_nodes.keys() & new_nodes.keys():
        old_node = old_nodes[key]
        new_node = new_nodes[key]
        node = dict(new_node)
        old_children = old_node.get("children")
        new_children = new_node.get("children")
        if isinstance(old_children, list) and isinstance(new_children, list):
            retained = [child for child in new_children if child not in additions]
            if retained == old_children:
                node["children"] = retained
        # A confirmed fact can replace provisional wording while bindings and data stay protected.
        if after_clarification and before.get("version") == after.get("version") == "1.0":
            kind = old_node.get("component")
            copy_fields = {"Text": ("text",), "Typography": ("text", "detail")}.get(kind, ())
            if kind == new_node.get("component"):
                for field in copy_fields:
                    if isinstance(old_node.get(field), str) and isinstance(node.get(field), str):
                        node[field] = old_node[field]
        comparable[key] = node
    return not preserves(before, {**after, "components": comparable})


@dataclass
class Budget:
    calls: int = 0
    searches: int = 0
    inputs: int = 0
    outputs: int = 0
    known: bool = True
    demo: bool = False
    input_limit: int = INPUT_TOKENS

    flight_calls: int = 0

    def add(self, stage, inputs, outputs):
        if stage == "search_flights":
            self.flight_calls += 1
            if self.flight_calls > 1:
                raise Problem("budget_exceeded")
            return
        if stage in ("search_docs", "search_web"):
            self.searches += 1
        else:
            self.calls += 1
            if inputs is None or outputs is None:
                self.known = False
            self.inputs += inputs or 0
            self.outputs += outputs or 0
        if self.calls > 3 or self.searches > 1 or self.inputs > self.input_limit or self.outputs > OUTPUT_TOKENS:
            raise Problem("budget_exceeded")
