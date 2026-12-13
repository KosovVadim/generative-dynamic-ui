"""A2UI 1.0 JSON Schema, surface lifecycle, server action, XSS, and citation validator."""

from __future__ import annotations

import copy
import json
import logging
import sys
from typing import Any
from urllib.parse import urljoin

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from ai_engine.catalog import A2UICatalog, SHARED_A2UI_DIR, SPEC_DIR
from ai_engine.schemas import SourceRef, ValidationResult
from ai_engine.security import sanitize_text


if str(SHARED_A2UI_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_A2UI_DIR))


def _log_schema_error(trace_id, message_index, error, *, component=None, component_index=None):
    if trace_id is None:
        return
    # Schema paths contain only keys from our schema. Instance values and keys
    # can come from user data, so keep them out of the journal.
    logging.getLogger("forma").info(
        "A2UI schema violation trace_id=%s message=%s component_index=%s component=%s rule=%s schema_path=%s",
        trace_id, message_index, component_index, component,
        error.validator, "/".join(map(str, error.absolute_schema_path)),
    )


_FUNCTION_CALL_STUB: dict[str, Any] = {
    "type": "object",
    "required": ["@call"],
    "properties": {
        "@call": {"type": "string", "not": {"const": "@index"}},
        "args": {"type": "object"},
    },
}

_COMPONENT_STUB: dict[str, Any] = {
    "type": "object",
    "required": ["id", "component"],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "component": {"type": "string", "minLength": 1},
    },
}


def _build_fast_validators(catalog_dict: dict[str, Any]) -> tuple[Draft202012Validator, Registry]:
    """Build a non-backtracking Registry where anyComponent and anyFunction are O(1) stubs.

    Actual component and @call schemas are dispatched directly by name in O(1) per node,
    eliminating exponential oneOf backtracking on nested @call expressions.
    """
    common = json.loads((SPEC_DIR / "common_types.json").read_text(encoding="utf-8"))
    wire = json.loads((SPEC_DIR / "agent_to_renderer.json").read_text(encoding="utf-8"))

    fast_catalog = copy.deepcopy(catalog_dict)
    defs = fast_catalog.setdefault("$defs", {})
    defs["anyFunction"] = _FUNCTION_CALL_STUB
    defs["anyComponent"] = _COMPONENT_STUB

    fast_wire = copy.deepcopy(wire)
    fast_wire["$defs"]["Component"] = _COMPONENT_STUB

    registry = Registry().with_resources(
        (uri, Resource.from_contents(document))
        for uri, document in {
            common["$id"]: common,
            urljoin(wire["$id"], "catalog.json"): fast_catalog,
            urljoin(common["$id"], "catalog.json"): fast_catalog,
            urljoin(fast_catalog["$id"], "catalog.json"): fast_catalog,
            fast_catalog["$id"]: fast_catalog,
            urljoin(fast_catalog["$id"], "common_types.json"): common,
        }.items()
    )
    return Draft202012Validator(fast_wire, registry=registry, format_checker=FormatChecker()), registry


def _iter_child_refs(node: dict[str, Any]) -> list[str]:
    refs: list[str] = []
    if isinstance(node.get("child"), str):
        refs.append(node["child"])
    children = node.get("children")
    if isinstance(children, list):
        refs.extend(c for c in children if isinstance(c, str))
    elif isinstance(children, dict) and isinstance(children.get("componentId"), str):
        refs.append(children["componentId"])
    if node.get("component") == "Conditional":
        for key in ("whenTrue", "whenFalse"):
            if isinstance(node.get(key), str):
                refs.append(node[key])
    for key in {
        "Flashcard": ("front", "back"),
        "Kanban": ("cardTemplate",),
        "SortableList": ("itemTemplate",),
    }.get(str(node.get("component")), ()):
        if isinstance(node.get(key), str):
            refs.append(node[key])
    if node.get("component") == "Tabs" and isinstance(node.get("tabs"), list):
        for tab in node["tabs"]:
            if isinstance(tab, dict) and isinstance(tab.get("child"), str):
                refs.append(tab["child"])
    return refs


def _validate_component_graph(
    components_map: dict[str, dict[str, Any]],
    errors: list[str],
    msg_idx: int,
) -> None:
    if not components_map:
        return
    if "root" not in components_map:
        errors.append(f"Message {msg_idx}: createSurface is missing required root component 'root'.")
        return

    # Use the same ID restrictions as the renderer.
    for cid, node in components_map.items():
        if not cid.isascii() or not cid.isidentifier() or len(cid) > 64:
            errors.append(
                f"Message {msg_idx}: component id '{cid}' must be a valid ASCII identifier up to 64 characters "
                "(letters, digits, and '_' only; no hyphens '-')."
            )
        for target in _iter_child_refs(node):
            if target not in components_map:
                errors.append(f"Message {msg_idx}: component '{cid}' references missing child '{target}'.")

    if "root" not in components_map:
        return

    seen: set[str] = set()

    def _visit(key: str, stack: set[str]) -> None:
        if key in stack:
            errors.append(f"Message {msg_idx}: cycle detected at component '{key}'.")
            return
        if len(stack) >= 32:
            errors.append(f"Message {msg_idx}: component tree exceeds maximum depth (32).")
            return
        if key in seen or key not in components_map:
            return
        next_stack = stack | {key}
        for child_id in _iter_child_refs(components_map[key]):
            _visit(child_id, next_stack)
        seen.add(key)

    _visit("root", set())
    if len(seen) != len(components_map):
        orphans = sorted(set(components_map) - seen)
        errors.append(f"Message {msg_idx}: unreachable orphan components from 'root': {', '.join(orphans[:5])}.")


class A2UIValidator:
    """Validates generated A2UI 1.0 messages via O(1) component/@call schema dispatch, graph, action, XSS, and citation checks."""

    def __init__(self, catalog: A2UICatalog) -> None:
        self.catalog = catalog
        self._wire_validator, self._registry = _build_fast_validators(catalog.raw)
        self._component_validators: dict[str, Draft202012Validator] = {}
        self._function_validators: dict[str, Draft202012Validator] = {}

    def _get_component_validator(self, ctype: str) -> Draft202012Validator:
        if ctype not in self._component_validators:
            catalog_uri = self.catalog.raw["$id"]
            common_uri = urljoin(catalog_uri, "common_types.json")
            wrapped = {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "allOf": [
                    {"$ref": f"{common_uri}#/$defs/ComponentCommon"},
                    {"$ref": f"{catalog_uri}#/components/{ctype}"},
                ],
                "unevaluatedProperties": False,
            }
            self._component_validators[ctype] = Draft202012Validator(
                wrapped, registry=self._registry, format_checker=FormatChecker()
            )
        return self._component_validators[ctype]

    def _get_function_validator(self, fn_name: str) -> Draft202012Validator:
        if fn_name not in self._function_validators:
            catalog_uri = self.catalog.raw["$id"]
            wrapped = {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "allOf": [
                    {"$ref": urljoin(catalog_uri, "common_types.json#/$defs/FunctionCommon")},
                    {"$ref": f"{catalog_uri}#/functions/{fn_name}"},
                ],
                "unevaluatedProperties": False,
            }
            self._function_validators[fn_name] = Draft202012Validator(
                wrapped, registry=self._registry, format_checker=FormatChecker()
            )
        return self._function_validators[fn_name]

    def _check_calls(self, node, errors, idx, trace_id, component=None, index=None):
        """Check each nested call once against its own function definition."""
        if len(errors) >= 8:
            return
        if isinstance(node, list):
            for value in node:
                self._check_calls(value, errors, idx, trace_id, component, index)
        elif isinstance(node, dict):
            for value in node.values():
                self._check_calls(value, errors, idx, trace_id, component, index)
            if "@call" not in node or node["@call"] == "@index":
                return
            name = node["@call"]
            if not isinstance(name, str) or not self.catalog.is_valid_function(name):
                errors.append(f"Message {idx}: unknown function '{name}'.")
                return
            for error in self._get_function_validator(name).iter_errors(node):
                _log_schema_error(trace_id, idx, error, component=component, component_index=index)
                errors.append(f"Message {idx}, function '{name}' at {error.json_path}: {error.message}")
                if len(errors) >= 8:
                    break

    def _validate_nodes(self, components, idx, errors, trace_id):
        nodes = {}
        for index, node in enumerate(components):
            if len(errors) >= 8:
                break
            cid, kind = node["id"], node["component"]
            if not isinstance(kind, str) or kind == "Surface" or not self.catalog.is_valid_component(kind):
                errors.append(f"Message {idx}, component '{cid}': unknown component '{kind}'.")
                continue
            if not isinstance(cid, str) or cid in nodes:
                errors.append(f"Message {idx}: duplicate or invalid component ID '{cid}'.")
                continue
            nodes[cid] = node
            for error in self._get_component_validator(kind).iter_errors(node):
                _log_schema_error(trace_id, idx, error, component=kind, component_index=index)
                errors.append(f"Component '{cid}' ({kind}) at {error.json_path}: {error.message}")
                if len(errors) >= 8:
                    break
            self._check_calls(node, errors, idx, trace_id, kind, index)
        return nodes

    def validate(
        self,
        payload: dict[str, Any],
        grounded_sources: list[SourceRef],
        existing_surfaces: set[str] | None = None,
        *,
        trace_id: str | None = None,
    ) -> ValidationResult:
        errors: list[str] = []
        warnings: list[str] = []

        if not isinstance(payload, dict):
            return ValidationResult(valid=False, errors=["Payload must be a JSON object."])

        messages = payload.get("messages")
        if not isinstance(messages, list) or not messages:
            return ValidationResult(valid=False, errors=["Missing or empty 'messages' list."])

        surfaces: set[str] = set(existing_surfaces or set())
        sanitized_messages: list[dict[str, Any]] = []
        graphs = {}

        for idx, msg in enumerate(messages, start=1):
            if not isinstance(msg, dict):
                errors.append(f"Message {idx} must be a JSON object.")
                continue

            # 1. JSON Schema validation against spec/agent_to_renderer.json + catalog
            schema_errors = sorted(self._wire_validator.iter_errors(msg), key=lambda e: list(e.path))
            if schema_errors:
                first_err = schema_errors[0]
                _log_schema_error(trace_id, idx, first_err)
                errors.append(f"Message {idx} schema error at {first_err.json_path}: {first_err.message[:200]}")
                self._sanitize_and_check_actions(msg, idx, errors)
                continue

            # 2. Surface lifecycle & catalogId checks
            if "createSurface" in msg:
                surface = msg["createSurface"]
                if surface.get("catalogId") != self.catalog.catalog_id:
                    errors.append(
                        f"Message {idx}: unexpected catalogId '{surface.get('catalogId')}', expected '{self.catalog.catalog_id}'."
                    )
                    continue
                sid = surface["surfaceId"]
                if sid in surfaces:
                    errors.append(f"Message {idx}: surface '{sid}' already exists.")
                    continue
                surfaces.add(sid)
                graphs[sid] = (idx, {})

            for op in ("updateComponents", "updateDataModel", "deleteSurface"):
                if op in msg:
                    sid = msg[op]["surfaceId"]
                    if sid not in surfaces:
                        errors.append(f"Message {idx}: unknown surfaceId '{sid}' for '{op}'.")
                    elif op == "deleteSurface":
                        surfaces.remove(sid)
                        graphs.pop(sid, None)

            data = msg.get("createSurface") or msg.get("updateComponents")
            if data:
                nodes = self._validate_nodes(data.get("components", []), idx, errors, trace_id)
                if data["surfaceId"] in graphs:
                    graphs[data["surfaceId"]][1].update(nodes)
            elif "callRendererFunction" in msg:
                self._check_calls(msg["callRendererFunction"]["callFunction"], errors, idx, trace_id)

            # 3. Server action whitelist & XSS string sanitization
            cleaned_msg = self._sanitize_and_check_actions(msg, idx, errors)
            sanitized_messages.append(cleaned_msg)

        # References may span messages. For edits only the backend has the complete tree.
        if not errors:
            for index, nodes in graphs.values():
                _validate_component_graph(nodes, errors, index)

        # 4. Grounded citations verification
        grounded_ids = {s.source_id for s in grounded_sources}
        raw_citations = payload.get("citations", [])
        verified_citations: list[dict[str, Any]] = []
        verified_source_ids: list[str] = []
        if isinstance(raw_citations, list):
            for cit in raw_citations:
                if not isinstance(cit, dict):
                    continue
                sid = str(cit.get("source_id", ""))
                if sid in grounded_ids:
                    verified_citations.append({
                        "source_id": sid,
                        "note": sanitize_text(str(cit.get("note", ""))),
                    })
                    verified_source_ids.append(sid)
                else:
                    warnings.append(f"Dropped ungrounded citation '{sid}'.")

        if errors:
            return ValidationResult(valid=False, errors=errors, warnings=warnings)

        sanitized_payload = {
            "summary": sanitize_text(str(payload.get("summary", ""))),
            "citations": verified_citations,
            "catalog_id": self.catalog.catalog_id,
            "messages": sanitized_messages,
        }
        return ValidationResult(
            valid=True,
            errors=[],
            warnings=warnings,
            sanitized_spec=sanitized_payload,
            verified_source_ids=verified_source_ids,
        )

    def _sanitize_and_check_actions(self, node: Any, msg_idx: int, errors: list[str]) -> Any:
        if isinstance(node, str):
            return sanitize_text(node)
        if isinstance(node, list):
            return [self._sanitize_and_check_actions(item, msg_idx, errors) for item in node]
        if isinstance(node, dict):
            if "event" in node and isinstance(node["event"], dict) and "name" in node["event"]:
                action_name = node["event"]["name"]
                if not isinstance(action_name, str) or not self.catalog.is_valid_action(action_name):
                    errors.append(f"Message {msg_idx}: server action '{action_name}' is not allowed.")
            return {k: self._sanitize_and_check_actions(v, msg_idx, errors) for k, v in node.items()}
        return node
