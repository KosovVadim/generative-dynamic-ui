"""A2UI 1.0 JSON Schema, surface lifecycle, server action, XSS, and citation validator."""

from __future__ import annotations

import json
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


def _guard_catalog_branches(catalog: dict[str, Any]) -> dict[str, Any]:
    """Skip recursive argument checks for branches with a different required tag."""
    definitions = catalog["$defs"].copy()
    for union, group, tag in (
        ("anyComponent", "components", "component"),
        ("anyFunction", "functions", "@call"),
    ):
        schema = definitions[union]
        branches = []
        for branch in schema["oneOf"]:
            name = branch.get("$ref", "").removeprefix(f"#/{group}/")
            target = catalog[group].get(name, {})
            # Keep the original reference and all its restrictions, including
            # evaluated-property annotations used by the enclosing wire schema.
            if target.get("type") == "object" and any(
                tag in part.get("required", [])
                and part.get("properties", {}).get(tag, {}).get("const") == name
                for part in [target, *target.get("allOf", [])]
            ):
                branch = {
                    "if": {"properties": {tag: {"const": name}}, "required": [tag]},
                    "then": branch,
                    "else": False,
                }
            branches.append(branch)
        definitions[union] = {**schema, "oneOf": branches}
    return {**catalog, "$defs": definitions}


def _build_validators(catalog_dict: dict[str, Any]) -> tuple[Draft202012Validator, Registry]:
    catalog_dict = _guard_catalog_branches(catalog_dict)
    common = json.loads((SPEC_DIR / "common_types.json").read_text(encoding="utf-8"))
    # unevaluatedProperties revalidates every nested call to discover the
    # evaluated names. All current branches declare the same envelope keys.
    defs = common["$defs"]
    call = defs["FunctionCall"]
    variants = [defs["IndexSystemFunction"], *catalog_dict["functions"].values()]
    if call.get("unevaluatedProperties") is False and all(
        set(variant.get("properties", {})) == {"@call", "args"} for variant in variants
    ):
        del call["unevaluatedProperties"]
        call["properties"] = dict.fromkeys([*defs["FunctionCommon"]["properties"], "args"], True)
        call["additionalProperties"] = False
    wire = json.loads((SPEC_DIR / "agent_to_renderer.json").read_text(encoding="utf-8"))
    registry = Registry().with_resources(
        (uri, Resource.from_contents(document))
        for uri, document in {
            common["$id"]: common,
            urljoin(wire["$id"], "catalog.json"): catalog_dict,
            urljoin(common["$id"], "catalog.json"): catalog_dict,
            urljoin(catalog_dict["$id"], "catalog.json"): catalog_dict,
            catalog_dict["$id"]: catalog_dict,
            urljoin(catalog_dict["$id"], "common_types.json"): common,
        }.items()
    )
    return Draft202012Validator(wire, registry=registry, format_checker=FormatChecker()), registry


class A2UIValidator:
    """Validates generated A2UI 1.0 messages against Vadim's JSON Schema, actions, XSS, and RAG citations."""

    def __init__(self, catalog: A2UICatalog) -> None:
        self.catalog = catalog
        self._wire_validator, self._registry = _build_validators(catalog.raw)
        self._component_validators: dict[str, Draft202012Validator] = {}

    def _diagnose_components(self, msg: dict[str, Any], msg_idx: int) -> list[str]:
        """Pinpoint exact component-level schema errors when top-level oneOf fails."""
        comps = None
        if isinstance(msg.get("createSurface"), dict):
            comps = msg["createSurface"].get("components")
        elif isinstance(msg.get("updateComponents"), dict):
            comps = msg["updateComponents"].get("components")
        if not isinstance(comps, list):
            return []

        found: list[str] = []
        for c in comps:
            if not isinstance(c, dict):
                found.append(f"Message {msg_idx}: component entry is not an object.")
                continue
            cid = c.get("id", "?")
            ctype = c.get("component")
            if not isinstance(ctype, str) or not self.catalog.is_valid_component(ctype):
                found.append(f"Message {msg_idx}, component '{cid}': unknown component '{ctype}'.")
                continue
            if ctype not in self._component_validators:
                catalog_uri = self.catalog.raw["$id"]
                wrapped = {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "$ref": f"{catalog_uri}#/components/{ctype}",
                }
                self._component_validators[ctype] = Draft202012Validator(
                    wrapped, registry=self._registry, format_checker=FormatChecker()
                )
            try:
                for err in self._component_validators[ctype].iter_errors(c):
                    path = ".".join(str(p) for p in err.path) or "root"
                    found.append(f"Component '{cid}' ({ctype}) at '{path}': {err.message}")
                    if len(found) >= 6:
                        return found
            except Exception as exc:
                found.append(f"Component '{cid}' ({ctype}): schema check error ({type(exc).__name__})")
                if len(found) >= 6:
                    return found
        return found

    def validate(
        self,
        payload: dict[str, Any],
        grounded_sources: list[SourceRef],
        existing_surfaces: set[str] | None = None,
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

        for idx, msg in enumerate(messages, start=1):
            if not isinstance(msg, dict):
                errors.append(f"Message {idx} must be a JSON object.")
                continue

            # 1. JSON Schema validation against spec/agent_to_renderer.json + catalog
            schema_errors = sorted(self._wire_validator.iter_errors(msg), key=lambda e: list(e.path))
            if schema_errors:
                comp_errors = self._diagnose_components(msg, idx)
                if comp_errors:
                    errors.extend(comp_errors)
                else:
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

            for op in ("updateComponents", "updateDataModel", "deleteSurface"):
                if op in msg:
                    sid = msg[op]["surfaceId"]
                    if sid not in surfaces:
                        errors.append(f"Message {idx}: unknown surfaceId '{sid}' for '{op}'.")
                    elif op == "deleteSurface":
                        surfaces.remove(sid)

            # 3. Server action whitelist & XSS string sanitization
            cleaned_msg = self._sanitize_and_check_actions(msg, idx, errors)
            sanitized_messages.append(cleaned_msg)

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
