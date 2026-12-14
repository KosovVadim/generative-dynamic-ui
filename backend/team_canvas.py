"""Apply verified messages using the team's catalog and preserve a restorable surface."""

import json
from copy import deepcopy
from functools import lru_cache

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog

from .canvas import check_state, require, valid_data_key, valid_key
from .domain import bounded


@lru_cache(maxsize=1)
def validator():
    return A2UIValidator(get_catalog())


def references(node):
    if "child" in node:
        yield node["child"]
    children = node.get("children", [])
    if isinstance(children, list):
        yield from children
    elif isinstance(children, dict):
        yield children["componentId"]
    if node["component"] == "Conditional":
        for key in ("whenTrue", "whenFalse"):
            if key in node:
                yield node[key]
    for key in {
        "Flashcard": ("front", "back"),
        "Kanban": ("cardTemplate",),
        "SortableList": ("itemTemplate",),
    }.get(node["component"], ()):
        yield node[key]
    if node["component"] == "Tabs":
        yield from (tab["child"] for tab in node["tabs"])


def validate_graph(nodes):
    seen = set()

    def visit(key, path):
        require(key in nodes, f"Missing component reference: {key!r}." if isinstance(key, str) and valid_key(key) else "Invalid component reference.")
        require(key not in path, f"Component cycle at {key!r}.")
        require(len(path) < 32, "Component graph must have fewer than 32 ancestor levels.")
        if key in seen:
            return
        for child in references(nodes[key]):
            visit(child, path | {key})
        seen.add(key)

    visit("root", set())
    unreachable = sorted(nodes.keys() - seen)[:8]
    require(not unreachable, f"Remove unused components or reference them from root: {', '.join(unreachable)}.")


def check_bindings(nodes, state):
    """The renderer rejects writes to missing fields and changes in value type."""
    programs = [n for n in nodes.values() if n["component"] == "CodeBlock"]
    if programs:
        require(len(programs) == 1, "Use a single program per surface.")
        user = state.get("user")
        raw = user.get("app") if isinstance(user, dict) else None
        require(isinstance(raw, str) and len(raw) <= 32000, "Initialize /user/app as JSON text.")
        try:
            require(isinstance(json.loads(raw), dict), "Expected an application object.")
        except (ValueError, RecursionError):
            require(False, "Invalid application state.")
    for node in nodes.values():
        if node["component"] not in {"Switch", "CheckBox", "NumberInput", "Slider", "TextField"}:
            continue
        binding = node.get("value")
        path = binding.get("@path") if isinstance(binding, dict) else None
        # Relative paths are resolved by the renderer for each template item.
        if not isinstance(path, str) or not path.startswith("/user/"):
            continue
        value = state
        for token in path[1:].split("/"):
            key = token.replace("~1", "/").replace("~0", "~")
            if isinstance(value, list) and key.isascii() and key.isdecimal() and len(key) < 10 and int(key) < len(value):
                value = value[int(key)]
            else:
                require(isinstance(value, dict) and key in value, f"Initialize {path} for {node['id']}.")
                value = value[key]
        if node["component"] in {"Switch", "CheckBox"}:
            require(type(value) is bool, f"Bind {node['id']} to a boolean field, e.g. /user/items/0/done.")
        elif node["component"] == "TextField":
            require(isinstance(value, str), f"Bind {node['id']} to a string field.")
        else:
            require(type(value) in (float, int), f"Bind {node['id']} to a numeric field.")


def update_state(state, path, value):
    if path in ("", "/"):
        require(isinstance(value, dict))
        return value
    require(path.startswith("/"))
    keys = [part.replace("~1", "/").replace("~0", "~") for part in path[1:].split("/")]
    require(len(keys) <= 16 and all(valid_data_key(key) for key in keys))
    target = state
    for key in keys[:-1]:
        if isinstance(target, list):
            require(key.isascii() and key.isdecimal() and int(key) < len(target))
            target = target[int(key)]
        else:
            require(isinstance(target, dict))
            target = target.setdefault(key, {})
    key = keys[-1]
    if isinstance(target, list):
        require(key.isascii() and key.isdecimal() and int(key) < len(target))
        if value is None:
            del target[int(key)]
        else:
            target[int(key)] = value
    else:
        require(isinstance(target, dict))
        if value is None:
            target.pop(key, None)
        else:
            target[key] = value
    return state


def apply_team(current, messages):
    require(not current or current.get("version") == "1.0")
    result = validator().validate(
        {"messages": messages}, [], {current["surfaceId"]} if current else set()
    )
    require(result.valid, "Messages do not match the backend A2UI catalog.")
    require(result.sanitized_spec["messages"] == messages)
    canvas = deepcopy(current)
    for event in result.sanitized_spec["messages"]:
        op = next(k for k in event if k != "version")
        require(op in ("createSurface", "updateComponents", "updateDataModel", "deleteSurface"))
        data = event[op]
        sid = data["surfaceId"]
        require(valid_key(sid), "Surface IDs must be 1–64 ASCII letters, digits, underscores or hyphens.")
        if op == "createSurface":
            require(not canvas, "Delete the old surface before creating a replacement.")
            canvas = {
                "version": "1.0",
                "surfaceId": sid,
                "catalogId": data["catalogId"],
                "components": {},
                "state": data.get("dataModel", {}),
            }
            for key in ("theme", "sendDataModel"):
                if key in data:
                    canvas[key] = data[key]
        else:
            require(canvas.get("surfaceId") == sid)
        if op == "deleteSurface":
            canvas = {}
        elif op == "updateDataModel":
            canvas["state"] = update_state(canvas["state"], data.get("path", "/"), data["value"])
        else:
            unique = set()
            for node in data.get("components", []):
                require(valid_key(node["id"]) and node["id"].isidentifier(),
                        "Component IDs must match ^[A-Za-z_][A-Za-z0-9_]{0,63}$. Update all references.")
                require(node["id"] not in unique, f"Duplicate component ID: {node['id']!r}.")
                unique.add(node["id"])
                canvas["components"][node["id"]] = node
    if canvas:
        require(len(canvas["components"]) <= 512 and isinstance(canvas["state"], dict))
        validate_graph(canvas["components"])
        check_bindings(canvas["components"], canvas["state"])
        check_state(canvas["state"], json_pointer=True)
    return bounded(canvas)
