"""Project the existing runtime catalog into a self-contained Responses schema."""
import json
from functools import lru_cache

from ai_engine.catalog import A2UICatalog, SPEC_DIR

COMPONENT_ID = r"^[A-Za-z_][A-Za-z0-9_]{0,63}$"
BASE = {"Layout", "Column", "Row", "Typography", "Text", "Conditional", "Metric"}
GROUPED = {"GroupSize", "CostBreakdown", "ItemGallery", "SlotEditor"}
MUTATIONS = {"appendItem", "removeItem", "updateItem", "makeItem", "resetValue", "setValue", "applyAssignments"}


def projected_catalog(catalog, analysis, request):
    """Use only allowlisted suggestions. Always retain types and calls needed for edits."""
    nodes = (request.current_ui_spec or {}).get("components") or {}
    names = BASE | set(analysis.suggested_components[:16])
    if not set(analysis.suggested_components) & catalog.components.keys():
        names.update({"TextField", "NumberInput", "Switch", "CheckBox", "List", "ProgressBar",
                      "Button", "Select", "Slider", "Table", "Card", "Tabs"})
    existing = nodes.values() if isinstance(nodes, dict) else nodes
    names.update(n.get("component") for n in existing if isinstance(n, dict))
    if analysis.needs_flights_tool:
        names.update({"Button", "TextField", "DateTimeInput", "Table", "List"})
    if names & {"CheckBox", "List"}:
        names.update({"CheckBox", "List", "ProgressBar"})
    if names & {"TextField", "Switch"}:
        names.update({"TextField", "Switch"})
    if names & {"SlotEditor", "ItemGallery"}:
        names.update(GROUPED | {"Card", "MediaTile"})
    names &= catalog.components.keys()
    if not nodes:
        # Only the dedicated compiler may emit a new program, never a partial template.
        names.discard("CodeBlock")
    functions = set(catalog.functions)
    if not nodes:
        if not names & GROUPED:
            functions.discard("collectionLabel")
        if not names & {"Button", "EditableDataGrid", "List"}:
            functions -= MUTATIONS
    # Keep the runtime catalog ID. A subset here affects generation only.
    return A2UICatalog({
        **catalog.raw,
        "components": {k: v for k, v in catalog.components.items() if k in names},
        "functions": {k: v for k, v in catalog.functions.items() if k in functions},
    })


@lru_cache(maxsize=2)
def _load(name):
    return json.loads((SPEC_DIR / name).read_text(encoding="utf-8"))["$defs"]


def _object(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def ui_schema(catalog, *, creating=False):
    """Bundle reachable local $refs, including recursive expressions. No remote resolution."""
    namespaces = {
        "wire": _load("agent_to_renderer.json"),
        "common": _load("common_types.json"),
        "cat": dict(catalog.raw["$defs"]),
    }
    for kind in ("components", "functions"):
        entries = getattr(catalog, kind)
        namespaces[kind] = entries
        union = "anyComponent" if kind == "components" else "anyFunction"
        namespaces["cat"][union] = {"oneOf": [{"$ref": f"#/{kind}/{k}"} for k in sorted(entries)]}
    defs = {}

    def ref(source, name):
        key = source + "_" + name
        if key not in defs:
            defs[key] = {}  # recursion guard
            origin = "cat" if source in ("components", "functions") else source
            defs[key] = project(namespaces[source][name], origin)
        return {"$ref": "#/$defs/" + key}

    def project(node, origin):
        if isinstance(node, list):
            return [project(v, origin) for v in node]
        if not isinstance(node, dict):
            return node
        result = {}
        for k, v in node.items():
            if k == "$ref":
                file, section, name = v.split("/")
                source = {"#": origin, "catalog.json#": "cat", "common_types.json#": "common"}[file]
                result.update(ref(source if section == "$defs" else section, name))
            elif k not in {"description", "default", "returnType", "allowedCallers", "examples"} or isinstance(v, dict):
                result[k] = project(v, origin)
        return result

    ops = ("CreateSurfaceMessage", "UpdateComponentsMessage", "UpdateDataModelMessage", "DeleteSurfaceMessage")
    if creating:
        ops = ("CreateSurfaceMessage",)
    text = {"type": "string"}
    schema = _object(
        messages={"type": "array", "minItems": 1, "maxItems": 64,
                  "items": {"oneOf": [ref("wire", op) for op in ops]}},
        summary=text, citations={"type": "array", "items": _object(source_id=text, note=text)},
    )
    surface = defs["wire_CreateSurfaceMessage"]["properties"]["createSurface"]
    surface["properties"]["catalogId"] = {"const": catalog.catalog_id}
    # Structured providers emit fields in schema order. Resolve bindings before the first branch.
    props = surface["properties"]
    props["components"] = props.pop("components")
    surface["required"].append("catalogId")
    if creating:
        schema["properties"]["messages"].update(maxItems=1, items=ref("wire", ops[0]))
        surface["required"].extend(["components", "dataModel"])
        props["surfaceId"]["pattern"] = r"^[A-Za-z0-9_-]{1,64}$"
    defs["common_ComponentId"]["pattern"] = COMPONENT_ID
    schema["$defs"] = defs
    return schema
