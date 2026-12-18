"""Build disposable, independently validated previews from provider deltas."""
from copy import deepcopy
import json
import re

from pydantic_core import from_json


def surface_snapshot(messages):
    if not messages or not isinstance(messages[0], dict):
        return None
    first = deepcopy(messages[0])
    surface = first.get("createSurface")
    if not isinstance(surface, dict):
        return None
    nodes = {}
    for message in messages:
        if "updateDataModel" in message:
            change = message["updateDataModel"]
            if change.get("surfaceId") != surface.get("surfaceId") or "value" not in change:
                break
            path = change.get("path", "")
            if not path:
                surface["dataModel"] = change["value"]
            elif path.startswith("/"):
                target = surface.setdefault("dataModel", {})
                *parents, field = [key.replace("~1", "/").replace("~0", "~") for key in path[1:].split("/")]
                for key in parents:
                    target = target[key]
                target[field] = change["value"]
            continue
        update = message.get("createSurface") or message.get("updateComponents")
        if not update or update.get("surfaceId") != surface.get("surfaceId"):
            break
        for node in update.get("components", []):
            if isinstance(node, dict) and isinstance(node.get("id"), str):
                nodes[node["id"]] = node
    if "root" not in nodes:
        return None
    # Keep only resolved branches. The final validator still checks the original graph.
    for node in nodes.values():
        children = node.get("children")
        if isinstance(children, list) and all(isinstance(key, str) for key in children):
            node["children"] = [key for key in children if key in nodes]
    if nodes["root"].get("children") == []:
        return None
    surface["components"] = list(nodes.values())
    return first


class PreviewStream:
    def __init__(self, emit, build=None, *, opening_only=False):
        self.emit = emit
        self.build = build
        self.last = None
        self.count = 0
        self.opening_only = opening_only and build is not None
        self.finished = False
        self.last_length = 0

    def needs_snapshot(self, delta):
        # Avoid joining every token of a long response, particularly guest source.
        return (self.emit is not None and not self.finished and self.count < 32
                and (self.opening_only or any(c in delta for c in "}][") or (self.build is not None and "," in delta)))

    def feed(self, content, delta):
        if not self.needs_snapshot(delta):
            return
        if self.opening_only:
            # Only parse the leading array. Never forward a fragment of guest source.
            start = re.match(r'\s*\{\s*"opening"\s*:\s*(?=\[)', content)
            if not start:
                if len(content) > 128:
                    self.finished = True
                return
            # Leave room for complete lines within the 32-frame validation budget.
            stride = 12 if self.count < 5 else 48
            if len(content) - self.last_length < stride and not any(c in delta for c in '"]'):
                return
            try:
                items, _ = json.JSONDecoder().raw_decode(content, start.end())
                self.finished = True
            except ValueError:
                try:
                    items = from_json(content[start.end():], allow_partial="trailing-strings")
                except ValueError:
                    return
            self.last_length = len(content)
            if isinstance(items, list) and all(isinstance(item, str) for item in items):
                try:
                    snapshot = self.build({"opening": items})
                except (ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError):
                    return
                self.publish(snapshot)
            return
        # Partial JSON omits unfinished strings. Only completed fields reach the builder.
        opening = self.build and "," in delta and (
            ('"opening"' in content[:64] and "]" not in content) or '"stops"' in content[:64])
        if not opening and not any(c in delta for c in "}]["):
            return
        try:
            # Partial data is only a candidate. Both validators run before a preview reaches the UI.
            end = max(content.rfind("}"), content.rfind("]"), content.rfind("[")) + 1
            if opening:
                end = max(end, content.rfind(",") + 1)
            data = from_json(content[:end], allow_partial=True)
            if self.build:
                snapshot = self.build(data)
            else:
                snapshot = surface_snapshot(data.get("messages", []))
        except (ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError):
            return
        self.publish(snapshot)

    def publish(self, snapshot):
        if snapshot and snapshot != self.last:
            self.last = snapshot
            self.count += 1
            self.emit(snapshot)
