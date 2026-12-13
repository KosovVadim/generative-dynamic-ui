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


def needs_consent(before, after):
    return not preserves(before, after)


@dataclass
class Budget:
    calls: int = 0
    searches: int = 0
    inputs: int = 0
    outputs: int = 0
    known: bool = True
    demo: bool = False
    input_limit: int = INPUT_TOKENS

    def add(self, stage, inputs, outputs):
        if stage == "search_docs":
            self.searches += 1
        else:
            self.calls += 1
            if inputs is None or outputs is None:
                self.known = False
            self.inputs += inputs or 0
            self.outputs += outputs or 0
        if self.calls > 3 or self.searches > 1 or self.inputs > self.input_limit or self.outputs > OUTPUT_TOKENS:
            raise Problem("budget_exceeded")
