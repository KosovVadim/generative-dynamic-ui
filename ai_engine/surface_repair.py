"""Conservative repairs for new, single-message surfaces. Always revalidate."""
from copy import deepcopy
import re

from ai_engine.a2ui_validator import _iter_child_refs

_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_RESERVED = {"constructor", "prototype", "__proto__"}


def normalize_ids(payload):
    messages = payload.get("messages") if isinstance(payload, dict) else None
    if not isinstance(messages, list) or len(messages) != 1 or not isinstance(messages[0], dict):
        return payload
    surface = messages[0].get("createSurface")
    nodes = surface.get("components") if isinstance(surface, dict) else None
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 512:
        return payload
    ids, children = set(), set()
    for node in nodes:
        if not isinstance(node, dict):
            return payload
        key = node.get("id")
        if (not isinstance(key, str) or not key or key in ids or key in _RESERVED
                or len(key) > 128 or not re.fullmatch(r"[\w -]+", key)):
            return payload
        ids.add(key)
        children.update(_iter_child_refs(node))
    # Never make a dangling reference valid by accidentally reusing its name.
    if children - ids:
        return payload
    names = {}
    if "root" not in ids:
        roots = ids - children
        if len(roots) != 1:
            return payload
        names[roots.pop()] = "root"
    for i, key in enumerate(sorted(ids)):
        if key not in names and not _ID.fullmatch(key):
            name = f"node_{i}"
            while name in ids:
                name += "_"
            names[key] = name
    if not names:
        return payload
    result = deepcopy(payload)
    surface = result["messages"][0]["createSurface"]

    def rewrite(obj, key):
        if isinstance(obj, dict) and isinstance(obj.get(key), str) and obj[key] in names:
            obj[key] = names[obj[key]]

    for node in surface["components"]:
        for key in ("id", "child", "jumpTo", "whenTrue", "whenFalse", "cardTemplate", "itemTemplate"):
            rewrite(node, key)
        if node.get("component") == "Flashcard":
            rewrite(node, "front")
            rewrite(node, "back")
        refs = node.get("children")
        if isinstance(refs, list):
            node["children"] = [names.get(v, v) if isinstance(v, str) else v for v in refs]
        else:
            rewrite(refs, "componentId")
        if node.get("component") == "Tabs" and isinstance(node.get("tabs"), list):
            for tab in node["tabs"]:
                rewrite(tab, "child")
    data = surface.get("dataModel")
    fixed = data.get("fixed") if isinstance(data, dict) else None
    if isinstance(fixed, dict):
        rewrite(fixed.get("guide"), "target")
    return result


def remove_unused_labels(payload, errors):
    # Only after all component schemas and actions have passed. Never delete controls,
    # hidden subtrees, navigation targets or labels from an existing workspace.
    if len(errors) != 1 or not errors[0].startswith("Message 1: unreachable orphan components"):
        return None
    messages = payload["messages"]
    if len(messages) != 1:
        return None
    surface = messages[0]["createSurface"]
    nodes = {n["id"]: n for n in surface["components"]}
    used, pending = set(), ["root"]
    while pending:
        key = pending.pop()
        if key not in used:
            used.add(key)
            pending.extend(_iter_child_refs(nodes[key]))
    extra = nodes.keys() - used
    if not extra or len(used) < 2:
        return None
    if any(nodes[k]["component"] not in ("Text", "Typography") or
           not isinstance(nodes[k].get("text"), str) or
           set(nodes[k]) - {"id", "component", "text", "variant"} for k in extra):
        return None
    if any(isinstance(n.get("jumpTo"), str) and n["jumpTo"] in extra for n in nodes.values()):
        return None
    data = surface.get("dataModel")
    fixed = data.get("fixed") if isinstance(data, dict) else None
    if isinstance(fixed, dict) and fixed.get("guide"):
        return None
    result = deepcopy(payload)
    result["messages"][0]["createSurface"]["components"] = [
        n for n in surface["components"] if n["id"] in used]
    return result


def prepare_new_surface(payload, catalog_id):
    """Supply omitted protocol constants, never override an explicit version or catalog."""
    messages = payload.get("messages") if isinstance(payload, dict) else None
    if not isinstance(messages, list) or len(messages) != 1 or not isinstance(messages[0], dict):
        return payload
    if not isinstance(messages[0].get("createSurface"), dict):
        return payload
    result = deepcopy(payload)
    message = result["messages"][0]
    message.setdefault("version", "1.0")
    surface = message["createSurface"]
    surface.setdefault("catalogId", catalog_id)
    surface.setdefault("surfaceId", "main")
    nodes = surface.get("components")
    if not isinstance(nodes, list):
        return result
    for node in nodes:
        if not isinstance(node, dict):
            continue
        kind = node.get("component")
        if kind in ("Text", "Typography", "Metric"):
            prop = "value" if kind == "Metric" else "text"
            if type(node.get(prop)) in (int, float):
                node[prop] = str(node[prop])
        if kind == "Text" and node.get("variant") in ("heading", "title", "subtitle"):
            node["variant"] = "body"
        if kind in ("Column", "Row", "Layout") and isinstance(node.get("children"), str):
            node["children"] = [node["children"]]
        if kind == "Card" and "child" not in node and isinstance(node.get("children"), list):
            if len(node["children"]) == 1 and isinstance(node["children"][0], str):
                node["child"] = node.pop("children")[0]
    return normalize_ids(result)
