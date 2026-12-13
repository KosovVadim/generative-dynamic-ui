"""Defensive checks for a small A2UI subset. Full catalog validation belongs to Agent Loop."""

import re
from copy import deepcopy

from .domain import Problem, bounded

VERSION = "v0.9.1"
CATALOG = "https://a2ui.org/specification/v0_9_1/catalogs/basic/catalog.json"
KEY = re.compile(r"[a-zA-Z0-9_-]{1,64}")
RESERVED = {"__proto__", "constructor", "prototype"}


def require(condition, detail=None):
    if not condition:
        raise Problem("invalid_ui", detail=detail)


def valid_key(key):
    return isinstance(key, str) and KEY.fullmatch(key) and key not in RESERVED


def valid_data_key(key):
    return isinstance(key, str) and bool(key) and key not in RESERVED


def check_state(value, depth=0, *, json_pointer=False):
    require(depth < 16, "Data model must have fewer than 16 nested levels.")
    if isinstance(value, dict):
        for key, child in value.items():
            if json_pointer:
                require(valid_data_key(key), "Data model keys cannot be empty or reserved.")
            else:
                require(valid_key(key), "Invalid legacy data model key.")
            check_state(child, depth + 1, json_pointer=json_pointer)
    if isinstance(value, list):
        for item in value:
            check_state(item, depth + 1, json_pointer=json_pointer)


def validate_tree(nodes):
    seen = set()

    def visit(key, depth):
        require(valid_key(key) and key in nodes and key not in seen and depth < 32)
        seen.add(key)
        node = nodes[key]
        kind = node.get("component")
        fields = set(node) - {"id", "component"}
        if kind in ("Row", "Column"):
            require(fields == {"children"} and isinstance(node["children"], list))
            for child in node["children"]:
                visit(child, depth + 1)
        elif kind == "Card":
            require(fields == {"child"})
            visit(node["child"], depth + 1)
        elif kind in ("Text", "TextField", "CheckBox", "Slider"):
            prop = "text" if kind in ("Text", "TextField") else "value"
            allowed = {
                "Text": {"text", "variant"},
                "TextField": {"text", "label"},
                "CheckBox": {"value", "label"},
                "Slider": {"value", "min", "max"},
            }
            require(prop in fields and fields <= allowed[kind])
            for field in fields:
                value = node[field]
                if isinstance(value, dict):
                    require(
                        field in (prop, "label")
                        and set(value) == {"path"}
                        and isinstance(value["path"], str)
                    )
                    require(
                        value["path"].startswith("/")
                        and all(valid_key(p) for p in value["path"][1:].split("/"))
                    )
                else:
                    if field in ("min", "max") or (kind == "Slider" and field == "value"):
                        require(type(value) in (int, float))
                    elif kind == "CheckBox" and field == "value":
                        require(type(value) is bool)
                    else:
                        require(isinstance(value, str))
        else:
            raise Problem("invalid_ui")

    visit("root", 0)
    require(len(nodes) == len(seen))


def apply_messages(current, messages):
    if not messages:
        return current
    if any(event.get("version") == "1.0" for event in messages):
        from .team_canvas import apply_team

        if current and current.get("version") != "1.0":
            # A legacy surface can only migrate via an explicit replacement.
            require(
                messages[0]
                == {"version": VERSION, "deleteSurface": {"surfaceId": current["surfaceId"]}}
            )
            return apply_team({}, messages[1:])
        return apply_team(current, messages)
    canvas = deepcopy(current)
    for event in messages:
        require(len(event) == 2 and event.get("version") == VERSION)
        op = next(k for k in event if k != "version")
        data = event[op]
        require(isinstance(data, dict) and valid_key(data.get("surfaceId")))
        surface = data["surfaceId"]
        if op == "createSurface":
            require(
                not canvas
                and set(data) == {"surfaceId", "catalogId"}
                and data["catalogId"] == CATALOG
            )
            canvas = {"surfaceId": surface, "catalogId": CATALOG, "components": {}, "state": {}}
            continue
        require(canvas.get("surfaceId") == surface)
        if op == "updateComponents":
            require(
                set(data) == {"surfaceId", "components"} and isinstance(data["components"], list)
            )
            changed = set()
            for node in data["components"]:
                require(
                    isinstance(node, dict)
                    and valid_key(node.get("id"))
                    and node["id"] not in changed
                )
                changed.add(node["id"])
                canvas["components"][node["id"]] = node
        elif op == "updateDataModel":
            require(set(data) == {"surfaceId", "path", "value"} and isinstance(data["path"], str))
            if data["path"] in ("", "/"):
                require(isinstance(data["value"], dict))
                canvas["state"].update(data["value"])
            else:
                require(data["path"].startswith("/") and valid_key(data["path"][1:]))
                canvas["state"][data["path"][1:]] = data["value"]
        elif op == "deleteSurface":
            require(set(data) == {"surfaceId"})
            canvas = {}
        else:
            raise Problem("invalid_ui")
    if canvas:
        require(len(canvas["components"]) <= 512)
        validate_tree(canvas["components"])
        check_state(canvas["state"])
    return bounded(canvas)
