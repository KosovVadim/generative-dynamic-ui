"""Apply verified messages using the team's catalog and preserve a restorable surface."""

from copy import deepcopy
from functools import lru_cache

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog
from ai_engine.data_model import apply_data_update

from .canvas import check_state, require, valid_key
from .domain import Problem, bounded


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
        require(key in nodes and key not in path and len(path) < 32)
        if key in seen:
            return
        for child in references(nodes[key]):
            visit(child, path | {key})
        seen.add(key)

    visit("root", set())
    require(len(seen) == len(nodes))


def apply_team(current, messages):
    require(not current or current.get("version") == "1.0")
    result = validator().validate(
        {"messages": messages},
        [],
        {current["surfaceId"]} if current else set(),
        existing_components=current.get("components"),
        existing_data_model=current.get("state"),
    )
    require(result.valid)
    require(result.sanitized_spec["messages"] == messages)
    canvas = deepcopy(current)
    for event in result.sanitized_spec["messages"]:
        op = next(k for k in event if k != "version")
        require(op in ("createSurface", "updateComponents", "updateDataModel", "deleteSurface"))
        data = event[op]
        sid = data["surfaceId"]
        require(valid_key(sid))
        if op == "createSurface":
            require(not canvas)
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
            try:
                canvas["state"] = apply_data_update(canvas["state"], data.get("path", "/"), data["value"])
            except ValueError as exc:
                raise Problem("invalid_ui") from exc
        else:
            unique = set()
            for node in data.get("components", []):
                require(valid_key(node["id"]) and node["id"] not in unique)
                unique.add(node["id"])
                canvas["components"][node["id"]] = node
    if canvas:
        require(len(canvas["components"]) <= 512 and isinstance(canvas["state"], dict))
        validate_graph(canvas["components"])
        check_state(canvas["state"])
    return bounded(canvas)
