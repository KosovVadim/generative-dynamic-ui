"""A2UI 1.0 data model update rules shared by validation and persistence."""

import re
from copy import deepcopy


_KEY = re.compile(r"[a-zA-Z0-9_-]{1,64}")
RESERVED_KEYS = {"__proto__", "constructor", "prototype"}


def valid_data_key(key: object) -> bool:
    return isinstance(key, str) and key not in RESERVED_KEYS and _KEY.fullmatch(key) is not None


def apply_data_update(state: dict, path: str, value) -> dict:
    """Apply a wire update, including root replacement and null deletion."""
    if path in ("", "/"):
        if not isinstance(value, dict):
            raise ValueError("root data model must be an object")
        return deepcopy(value)

    keys = path[1:].split("/")
    if not path.startswith("/") or len(keys) > 16 or not all(map(valid_data_key, keys)):
        raise ValueError("invalid data model update path")

    target = state
    for key in keys[:-1]:
        if isinstance(target, list):
            if not key.isdecimal() or int(key) >= len(target):
                raise ValueError("data model array index does not exist")
            target = target[int(key)]
        elif isinstance(target, dict):
            target = target.setdefault(key, {})
        else:
            raise ValueError("cannot update a child of a scalar")

    key = keys[-1]
    if isinstance(target, list):
        if not key.isdecimal() or int(key) >= len(target):
            raise ValueError("data model array index does not exist")
        if value is None:
            del target[int(key)]
        else:
            target[int(key)] = deepcopy(value)
    elif isinstance(target, dict):
        if value is None:
            target.pop(key, None)
        else:
            target[key] = deepcopy(value)
    else:
        raise ValueError("cannot update a child of a scalar")
    return state
