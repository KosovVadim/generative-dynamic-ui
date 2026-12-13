"""Fast A2UI 1.0 JSON Schema, graph, binding, surface lifecycle, action, XSS, and citation validator."""

from __future__ import annotations

import copy
import json
import sys
from typing import Any
from urllib.parse import urljoin

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from ai_engine.catalog import A2UICatalog, SHARED_A2UI_DIR, SPEC_DIR
from ai_engine.data_model import RESERVED_KEYS, apply_data_update, valid_data_key
from ai_engine.schemas import SourceRef, ValidationResult
from ai_engine.security import sanitize_text


if str(SHARED_A2UI_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_A2UI_DIR))


def _make_format_checker() -> FormatChecker:
    """Create a Draft202012 FormatChecker where date-time requires a time separator."""
    checker = FormatChecker()

    @checker.checks("date-time")
    def _is_datetime(value: object) -> bool:
        if not isinstance(value, str):
            return True
        if "T" not in value and "t" not in value and " " not in value:
            return False
        from datetime import datetime

        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            return True
        except ValueError:
            return False

    return checker


_FUNCTION_CALL_STUB: dict[str, Any] = {
    "type": "object",
    "required": ["@call"],
    "properties": {
        "@call": {"type": "string", "minLength": 1},
        "args": {"type": "object"},
    },
    "additionalProperties": False,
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
    fast_wire.setdefault("$defs", {})["Component"] = {
        "type": "object",
        "required": ["id", "component"],
    }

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
    return Draft202012Validator(fast_wire, registry=registry, format_checker=_make_format_checker()), registry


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


def _collect_paths(node: Any, out: list[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _collect_paths(item, out)
    elif isinstance(node, dict):
        if "@path" in node and isinstance(node["@path"], str):
            out.append(node["@path"])
        for v in node.values():
            if isinstance(v, (dict, list)):
                _collect_paths(v, out)


def _has_pointer(data_model: dict[str, Any], ptr: str) -> bool:
    if ptr in ("", "/"):
        return True
    if not ptr.startswith("/"):
        return False
    cur: Any = data_model
    for token in ptr[1:].split("/"):
        part = token.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, list) and part.isdecimal() and int(part) < len(cur):
            cur = cur[int(part)]
        elif isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False
    return True


_WRITE_CALLS = {"setValue", "appendItem", "removeItem", "updateItem", "resetValue", "stepIndex"}
_BINDING_ONLY_FIELDS = {
    "ChoicePicker": "value", "EditableDataGrid": "rows", "NumberInput": "value", "Select": "value",
}


def _action_targets(node: Any):
    if isinstance(node, dict):
        call = node.get("functionCall")
        if isinstance(call, dict):
            name, args = call.get("@call"), call.get("args")
            if isinstance(args, dict):
                if name in _WRITE_CALLS:
                    yield name, args.get("target")
                elif name == "applyAssignments":
                    for step in args["steps"]:
                        yield name, step["target"]
        for value in node.values():
            yield from _action_targets(value)
    elif isinstance(node, list):
        for value in node:
            yield from _action_targets(value)


def _writable_template_nodes(components: dict[str, dict[str, Any]]) -> set[str]:
    """Find components whose relative bindings resolve inside an editable collection."""
    seen: set[tuple[str, bool]] = set()
    pending = [("root", False)]
    while pending:
        cid, writable = pending.pop()
        if (cid, writable) in seen or cid not in components:
            continue
        seen.add((cid, writable))
        node = components[cid]
        template_id, template_path = None, None
        if isinstance(node.get("children"), dict):
            template = node["children"]
            template_id, template_path = template.get("componentId"), template.get("path")
        elif node.get("component") in {"Kanban", "SortableList"}:
            template_id = node.get("cardTemplate") or node.get("itemTemplate")
            template_path = node.get("items", {}).get("@path")
        for child in _iter_child_refs(node):
            scope = writable
            if child == template_id:
                scope = isinstance(template_path, str) and (
                    template_path.startswith("/user/") or (writable and not template_path.startswith("/"))
                )
            pending.append((child, scope))
    return {cid for cid, writable in seen if writable and (cid, False) not in seen}


def _validate_semantic_bindings(
    components_map: dict[str, dict[str, Any]],
    data_model: dict[str, Any] | None,
    errors: list[str],
    msg_idx: int,
) -> None:
    """Verify writable input paths, initial dataModel values, and connected filters/sliders."""
    input_types = {
        "TextField", "NumberInput", "Slider", "CheckBox", "Select", "DateTimeInput",
        "ChoicePicker", "Switch", "RangeSlider", "SearchInput", "RadioGroup",
    }
    filter_types = {"Slider", "RangeSlider", "SearchInput", "Switch"}
    display_types = {"Text", "Metric", "Badge", "ProgressBar", "Table", "List", "EditableDataGrid", "BarChart", "LineChart", "PieChart", "Conditional"}

    writable_paths: set[str] = set()
    filter_paths: dict[str, str] = {}
    display_or_action_paths: set[str] = set()
    has_collection_display = False
    template_nodes = _writable_template_nodes(components_map)

    for cid, node in components_map.items():
        ctype = node.get("component")
        if ctype in {"Table", "List", "EditableDataGrid"}:
            has_collection_display = True

        binding = node.get("value") if ctype in input_types else None
        if ctype == "EditableDataGrid":
            binding = node.get("rows")
        if isinstance(binding, dict) and "@path" in binding:
            p = binding["@path"]
            if not isinstance(p, str) or any(seg in RESERVED_KEYS for seg in p.split("/")):
                errors.append(f"Message {msg_idx}: component '{cid}' ({ctype}) has invalid writable path '{p}'.")
            elif p.startswith("/"):
                writable_paths.add(p)
                if ctype in filter_types:
                    filter_paths[cid] = p
            elif cid not in template_nodes:
                errors.append(f"Message {msg_idx}: component '{cid}' ({ctype}) uses a relative writable path outside a /user template.")

        if ctype in display_types:
            paths: list[str] = []
            _collect_paths(node, paths)
            display_or_action_paths.update(p for p in paths if p.startswith("/"))

        for prop, action in node.items():
            if prop in {"action", "addAction", "removeAction", "submitAction"}:
                paths = []
                _collect_paths(action, paths)
                display_or_action_paths.update(p for p in paths if p.startswith("/"))

        for name, target in _action_targets(node):
            if not isinstance(target, str) or not target.startswith("/user/") or not all(
                map(valid_data_key, target.removeprefix("/user/").split("/"))
            ):
                errors.append(f"Message {msg_idx}: component '{cid}' action {name} has invalid /user target.")
            elif data_model is not None and not _has_pointer(data_model, target):
                errors.append(f"Message {msg_idx}: component '{cid}' action {name} target '{target}' is missing initial value in dataModel.")

    if has_collection_display and filter_paths:
        for cid, pointer in filter_paths.items():
            if pointer not in display_or_action_paths:
                errors.append(
                    f"Message {msg_idx}: filter/slider '{cid}' bound to '{pointer}' is not connected to any result or action."
                )

    if data_model is not None and writable_paths:
        for p in sorted(writable_paths):
            if p.startswith("/server/"):
                continue
            if not _has_pointer(data_model, p):
                errors.append(f"Message {msg_idx}: input binding '{p}' is missing initial value in dataModel.")


def _validate_component_graph(
    components_map: dict[str, dict[str, Any]],
    require_root: bool,
    errors: list[str],
    msg_idx: int,
) -> None:
    if not components_map:
        return
    if require_root and "root" not in components_map:
        errors.append(f"Message {msg_idx}: createSurface is missing required root component 'root'.")
        return

    # Verify all component IDs are valid UAX #31 identifiers and child IDs exist
    for cid, node in components_map.items():
        if not cid.isidentifier():
            errors.append(
                f"Message {msg_idx}: component id '{cid}' must be a valid UAX #31 identifier "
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
    if require_root and len(seen) != len(components_map):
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
                wrapped, registry=self._registry, format_checker=_make_format_checker()
            )
        return self._component_validators[ctype]

    def _get_function_validator(self, fn_name: str) -> Draft202012Validator:
        if fn_name not in self._function_validators:
            catalog_uri = self.catalog.raw["$id"]
            wrapped = {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$ref": f"{catalog_uri}#/functions/{fn_name}",
            }
            self._function_validators[fn_name] = Draft202012Validator(
                wrapped, registry=self._registry, format_checker=_make_format_checker()
            )
        return self._function_validators[fn_name]

    def _validate_calls_bottom_up(
        self,
        node: Any,
        context_label: str,
        errors: list[str],
        depth: int = 0,
    ) -> None:
        """Validate every @call dict once in bottom-up order without backtracking."""
        if depth > 12:
            errors.append(f"{context_label}: expression nesting exceeds maximum depth (12).")
            return
        if isinstance(node, list):
            for item in node:
                self._validate_calls_bottom_up(item, context_label, errors, depth + 1)
            return
        if not isinstance(node, dict):
            return

        for val in node.values():
            if isinstance(val, (dict, list)):
                self._validate_calls_bottom_up(val, context_label, errors, depth + 1)

        if "@call" in node:
            fn_name = node.get("@call")
            if not isinstance(fn_name, str) or not self.catalog.is_valid_function(fn_name):
                errors.append(f"{context_label}: unknown function '@call': '{fn_name}'.")
                return
            fn_validator = self._get_function_validator(fn_name)
            for err in fn_validator.iter_errors(node):
                path = ".".join(str(p) for p in err.path) or "root"
                errors.append(f"{context_label} (@call {fn_name}) at '{path}': {err.message}")
                if len(errors) >= 8:
                    return

    def _validate_components(
        self,
        comps: list[Any],
        msg_idx: int,
        errors: list[str],
    ) -> dict[str, dict[str, Any]]:
        comp_map: dict[str, dict[str, Any]] = {}
        for c in comps:
            if not isinstance(c, dict):
                errors.append(f"Message {msg_idx}: component entry must be an object.")
                continue
            cid = c.get("id")
            ctype = c.get("component")
            if not isinstance(cid, str) or not cid:
                errors.append(f"Message {msg_idx}: component missing string 'id'.")
                continue
            if cid in comp_map:
                errors.append(f"Message {msg_idx}: duplicate component id '{cid}'.")
                continue
            comp_map[cid] = c

            if not isinstance(ctype, str) or not self.catalog.is_valid_component(ctype):
                errors.append(f"Message {msg_idx}, component '{cid}': unknown component '{ctype}'.")
                continue

            field = _BINDING_ONLY_FIELDS.get(ctype)
            if field:
                pointer = c.get(field)
                if isinstance(pointer, str) and pointer.startswith("/user/"):
                    c[field] = {"@path": pointer}

            # Unwrap accidental single-element array on List.children template: [{"componentId": ..., "path": ...}] -> {"componentId": ..., "path": ...}
            if (
                ctype == "List"
                and isinstance(c.get("children"), list)
                and len(c["children"]) == 1
                and isinstance(c["children"][0], dict)
                and "componentId" in c["children"][0]
            ):
                c["children"] = c["children"][0]

            comp_validator = self._get_component_validator(ctype)
            comp_errs = list(comp_validator.iter_errors(c))
            has_prop_err = any(list(e.path) for e in comp_errs)
            for err in comp_errs:
                path = ".".join(str(p) for p in err.path) or "root"
                if has_prop_err and path == "root" and "Unevaluated properties are not allowed" in err.message:
                    continue
                errors.append(f"Component '{cid}' ({ctype}) at '{path}': {err.message}")
                if len(errors) >= 8:
                    return comp_map

            self._validate_calls_bottom_up(c, f"Component '{cid}' ({ctype})", errors)
            if len(errors) >= 8:
                return comp_map
        return comp_map

    def validate(
        self,
        payload: dict[str, Any],
        grounded_sources: list[SourceRef],
        existing_surfaces: set[str] | None = None,
        existing_components: dict[str, dict[str, Any]] | None = None,
        existing_data_model: dict[str, Any] | None = None,
    ) -> ValidationResult:
        errors: list[str] = []
        warnings: list[str] = []

        if not isinstance(payload, dict):
            return ValidationResult(valid=False, errors=["Payload must be a JSON object."])

        messages = payload.get("messages")
        if not isinstance(messages, list) or not messages:
            return ValidationResult(valid=False, errors=["Missing or empty 'messages' list."])

        surfaces: set[str] = set(existing_surfaces or set())
        existing_id = next(iter(surfaces)) if len(surfaces) == 1 else None
        components_by_surface = {existing_id: dict(existing_components or {})}
        models_by_surface = {existing_id: copy.deepcopy(existing_data_model)}
        touched: dict[str, int] = {}
        created: set[str] = set()
        sanitized_messages: list[dict[str, Any]] = []

        for idx, raw_msg in enumerate(messages, start=1):
            if not isinstance(raw_msg, dict):
                errors.append(f"Message {idx} must be a JSON object.")
                continue

            msg = copy.deepcopy(raw_msg)

            # Normalize rootId="root" if present; reject any other rootId
            if isinstance(msg.get("createSurface"), dict) and "rootId" in msg["createSurface"]:
                root_id = msg["createSurface"].pop("rootId")
                if root_id != "root":
                    errors.append(f"Message {idx}: createSurface.rootId must be 'root', got '{root_id}'.")
                    continue

            # 1. Fast structural envelope check (Component is an O(1) stub in fast_wire)
            schema_errors = sorted(self._wire_validator.iter_errors(msg), key=lambda e: list(e.path))
            if schema_errors:
                first_err = schema_errors[0]
                loc = ".".join(str(p) for p in first_err.path) or "root"
                errors.append(f"Message {idx} schema error at '{loc}': {first_err.message[:200]}")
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
                created.add(sid)
                comps = surface.get("components", [])
                components_by_surface[sid] = self._validate_components(comps, idx, errors)
                models_by_surface[sid] = self._sanitize_and_check_actions(surface.get("dataModel", {}), idx, [])
                touched[sid] = idx

            for op in ("updateComponents", "updateDataModel", "deleteSurface"):
                if op in msg:
                    sid = msg[op]["surfaceId"]
                    if sid not in surfaces:
                        errors.append(f"Message {idx}: unknown surfaceId '{sid}' for '{op}'.")
                    elif op == "deleteSurface":
                        surfaces.remove(sid)
                        components_by_surface.pop(sid, None)
                        models_by_surface.pop(sid, None)
                        touched.pop(sid, None)
                        created.discard(sid)
                    elif op == "updateComponents":
                        comps = msg[op].get("components", [])
                        updated_map = self._validate_components(comps, idx, errors)
                        components_by_surface.setdefault(sid, {}).update(updated_map)
                        touched[sid] = idx
                    elif op == "updateDataModel":
                        self._validate_calls_bottom_up(msg[op], f"Message {idx} (updateDataModel)", errors)
                        update = msg[op]
                        model = models_by_surface.get(sid)
                        path = update.get("path", "/")
                        if model is not None or path in ("", "/"):
                            try:
                                value = self._sanitize_and_check_actions(update["value"], idx, [])
                                models_by_surface[sid] = apply_data_update(model or {}, path, value)
                            except ValueError as exc:
                                errors.append(f"Message {idx} (updateDataModel): {exc}.")
                        touched[sid] = idx

            sanitized_messages.append(self._sanitize_and_check_actions(msg, idx, errors))

        if not errors:
            for sid, idx in touched.items():
                components = components_by_surface.get(sid, {})
                if components:
                    _validate_component_graph(
                        components, require_root="root" in components or sid in created, errors=errors, msg_idx=idx
                    )
                    _validate_semantic_bindings(components, models_by_surface.get(sid), errors, idx)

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
            deduped = list(dict.fromkeys(errors))
            return ValidationResult(valid=False, errors=deduped, warnings=warnings)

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
