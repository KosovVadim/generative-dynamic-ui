"""A2UI 1.0 catalog loader & subset selector backed by shared/a2ui/catalog.json."""

from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from ai_engine.config import ROOT_DIR


SHARED_A2UI_DIR = ROOT_DIR / "shared" / "a2ui"
FULL_CATALOG_PATH = SHARED_A2UI_DIR / "catalog.json"
SPEC_DIR = SHARED_A2UI_DIR / "spec"

if str(SHARED_A2UI_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_A2UI_DIR))

from select_catalog import select_catalog  # noqa: E402



COMPOSITION_COMPONENTS = (
    "Layout", "Typography", "MediaTile", "Pinboard",
    "GroupSize", "ItemGallery", "SlotEditor", "CostBreakdown",
)

DEFAULT_MVP_COMPONENTS: list[str] = [
    "Column",
    "Row",
    "Grid",
    "Card",
    "Tabs",
    "Conditional",
    "Text",
    "Metric",
    "Badge",
    "TextField",
    "NumberInput",
    "Button",
    "CheckBox",
    "ChoicePicker",
    "Select",
    "Slider",
    "DateTimeInput",
    "List",
    "Table",
    "Timeline",
    "BarChart",
    "LineChart",
    "PieChart",
    "Map",
    "RangeSlider",
    "RadioGroup",
    "Switch",
    "SearchInput",
    "Calendar",
    "Kanban",
    "SortableList",
    "EditableDataGrid",
    "ProgressBar",
    "Stepper",
    "Timer",
    "Flashcard",
    *COMPOSITION_COMPONENTS,
]

DEFAULT_MVP_FUNCTIONS: list[str] = [
    "collectionLabel",
    "sumBy",
    "countItems",
    "filterRows",
    "sortRows",
    "formatCurrency",
    "chooseText",
    "greaterThan",
    "appendItem",
    "removeItem",
    "updateItem",
    "resetValue",
    "applyAssignments",
    "formatNumber",
    "required",
    "makeItem",
    "itemField",
    "numberMatches",
    "stepIndex",
    "setValue",
]

ALLOWED_SERVER_ACTIONS: set[str] = {
    "search_flights",
    "request_memory_save",
    "confirm_pending_action",
    "cancel_pending_action",
    "refresh_data",
}


class A2UICatalog:
    """Wrapper around Vadim's A2UI 1.0 catalog (full or subset) for prompting & validation."""

    def __init__(self, raw_catalog: dict[str, Any]) -> None:
        self.raw: dict[str, Any] = raw_catalog
        self.catalog_id: str = str(raw_catalog["catalogId"])
        self.protocol_version: str = str(raw_catalog.get("protocolVersion", "1.0"))
        self.components: dict[str, dict[str, Any]] = raw_catalog.get("components", {})
        self.functions: dict[str, dict[str, Any]] = raw_catalog.get("functions", {})
        self.instructions: str = str(raw_catalog.get("instructions", ""))
        self.allowed_actions: set[str] = set(ALLOWED_SERVER_ACTIONS)

    @classmethod
    def from_subset(
        cls,
        component_names: list[str] | None = None,
        function_names: list[str] | None = None,
        catalog_path: Path = FULL_CATALOG_PATH,
    ) -> "A2UICatalog":
        full = json.loads(catalog_path.read_text(encoding="utf-8"))
        req_comps = [c for c in (component_names or DEFAULT_MVP_COMPONENTS) if c in full["components"]]
        req_funcs = [f for f in (function_names or DEFAULT_MVP_FUNCTIONS) if f in full["functions"]]
        subset = select_catalog(full, req_comps, req_funcs)
        return cls(subset)

    @classmethod
    def from_full(cls, catalog_path: Path = FULL_CATALOG_PATH) -> "A2UICatalog":
        full = json.loads(catalog_path.read_text(encoding="utf-8"))
        return cls(full)

    def is_valid_component(self, component_type: str) -> bool:
        return component_type in self.components

    def is_valid_function(self, fn_name: str) -> bool:
        return fn_name in self.functions

    def is_valid_action(self, action_name: str) -> bool:
        return action_name in self.allowed_actions

    @staticmethod
    def _extract_props_and_required(schema: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], set[str]]:
        props: dict[str, dict[str, Any]] = dict(schema.get("properties", {}))
        required: set[str] = set(schema.get("required", []))
        for sub in schema.get("allOf", []):
            if isinstance(sub, dict):
                props.update(sub.get("properties", {}))
                required.update(sub.get("required", []))
        ordered = {k: v for k, v in props.items() if k not in {"id", "component"}}
        return ordered, required

    def to_compact_prompt_spec(self, component_names: set[str] | None = None) -> str:
        """Return a token-efficient summary of the A2UI 1.0 subset catalog with enums and shapes."""
        lines = [
            f"A2UI 1.0 Catalog ID: {self.catalog_id}",
            f"Rules: {self.instructions}",
            "Components (flat list with 'id', 'component'; * = required):",
        ]
        for name, schema in sorted(self.components.items()):
            if component_names is not None and name not in component_names:
                continue
            props, required = self._extract_props_and_required(schema)
            formatted: list[str] = []
            for p, pmeta in list(props.items())[:12]:
                tag = f"*{p}" if p in required else p
                if isinstance(pmeta, dict) and isinstance(pmeta.get("enum"), list):
                    tag += f"({'|'.join(str(x) for x in pmeta['enum'])})"
                formatted.append(tag)
            lines.append(f"- {name}: {', '.join(formatted)}")

        visible = self.components.keys() if component_names is None else self.components.keys() & component_names
        grouped = visible & {"GroupSize", "ItemGallery", "SlotEditor", "CostBreakdown"}
        fn_sigs: list[str] = []
        for fname, fschema in sorted(self.functions.items()):
            if fname == "collectionLabel" and not grouped:
                continue
            arg_props = list(fschema.get("properties", {}).get("args", {}).get("properties", {}).keys())
            if not arg_props:
                for sub in fschema.get("allOf", []):
                    if isinstance(sub, dict):
                        arg_props.extend(sub.get("properties", {}).get("args", {}).get("properties", {}).keys())
            fn_sigs.append(f"{fname}({', '.join(arg_props)})" if arg_props else fname)
        lines.append("Client functions (@call, ALWAYS wrap params in 'args': {\"@call\": name, \"args\": {...}}) — use ONLY these exact names (NEVER invent 'equals'): " + "; ".join(fn_sigs))
        if {"sumBy", "countItems", "filterRows"} <= self.functions.keys():
            lines.append('sumBy: numeric fields only. Count checked booleans via countItems on filterRows with op="equals", value=true.')
        if "chooseText" in self.functions:
            lines.append("chooseText: whenTrue and whenFalse MUST be strings (e.g. '0', NEVER raw numbers like 0 or booleans).")
        # Match shape hints to the prompt view, not the full validator catalog.
        if grouped:
            lines.extend([
                'Bind collection to /user/plan={groups:[{id,label,length,rate?,slots:[{id,title,itemIds:[]}]}],tail?,fees?:[{label,rate,basis:"unit"|"fixed"}]}. Unique IDs. First length slots active (1..60), each item assigned once within its group. Quantity only: replace slots with maximum, optional minimum.',
                'Bind items to /fixed/items=[{id,group,title,category?,description?,mediaId?,detail?,price?}] or []. Gallery and SlotEditor require slots. GroupSize.group=group ID. Share selectedId via /user/selection initialized to group ID.',
                'CostBreakdown sums length × rate, fees and selected prices. unit/groupUnit forms like день|дня|дней, gallery/editor unit=День. collectionLabel kind=total (unit=currency, include items), group (group=ID), count or units (includes tail).',
            ])
        if visible & {"MediaTile", "Pinboard", "ItemGallery"}:
            lines.append("Only use relevant host asset/mediaId keys: prague vienna bridge castle letna square belvedere schonbrunn prater opera central-europe (fixed Prague–Vienna diagram). Otherwise omit images. No URLs.")
        shapes = {
            "Layout": "children=[IDs]. jumpTo targets Layout ID. pair keeps two columns, split stacks on mobile.",
            "Typography": "text and detail are DynamicString. jumpTo targets Layout ID.",
            "Pinboard": "pins=@path to [{id,label,x,y}] in percent. Use Map for geography.",
            "Column": "children=[IDs], justify, align, weight (NO gap prop)",
            "Row": "children=[IDs], align=start, justify, weight (NO gap prop). For two panes use two Column children with weight 2 and 1.",
            "Map": "markers=[{id,label,position:{lat,lon}}], selectedId=@path",
            "Button": "child=Text id; action={'functionCall':{'@call':...,'args':{...}}} or {'event':{'name':...}} (NEVER put @call directly on action)",
            "List": "children={componentId,path} (object for templates, NEVER array [])",
            "Select": "options=[{id,label}]",
            "RadioGroup": "options=[{id,label}], no placeholder",
            "Slider": "uses steps (integer, NEVER 'step')",
            "ChoicePicker": "options=[{value,label}]",
            "Table": "columns=[{key,label,format?}], format=text|number|boolean|date, rows=@path or [{id, primitive values only}]",
            "Metric": "value=DynamicString (use formatCurrency for money); tone is static; no weight property",
            "Badge": "tone MUST be static string (NEVER @call)",
            "EditableDataGrid": 'rows={"@path":"/user/items"} to a prefilled array [{id,...}]; columns=[{key,label,format?,editable:true}]',
            "BarChart": "series=[{id,label?,points:[{category,value}]}]",
            "LineChart": "series=[{id,label?,points:[{category,value}]}]",
            "PieChart": "slices=[{id,label,value}]",
            "Grid": "children=[IDs]; gap=compact|normal|wide",
            "Calendar": "events=[{id,label,date:'YYYY-MM-DD',endDate?}]",
            "Stepper": "steps=[{id,label}]",
            "Kanban": "groups=[{id,label}], cardTemplate=child id with relative @path",
            "SortableList": "itemTemplate=child id with relative @path",
            "Flashcard": "front/back=child IDs",
            "RangeSlider": "value=[min,max]",
            "Timer": "state={status:'idle',elapsedMs:0}",
        }
        for name, hint in shapes.items():
            if name in visible:
                lines.append(f"{name}: {hint}")
        if "removeItem" in self.functions and visible & {"List", "EditableDataGrid", "SortableList"}:
            lines.append("For row removal use local removeItem with relative item ID.")
        # Only expose events dispatched by the workspace's generated Button handler.
        if "search_flights" in self.allowed_actions and "Button" in self.components and (
            component_names is None or "Button" in component_names
        ):
            lines.append(
                'Only server event: explicit Button click for flight search with known route. '
                'action={"event":{"name":"search_flights","context":{"date":{"@path":"/user/date"}}}} '
                '(YYYY-MM-DD). Read results from /server/offers.'
            )
        else:
            lines.append("No server events available.")
        return "\n".join(lines)


@lru_cache(maxsize=1)
def get_catalog() -> A2UICatalog:
    """Return cached default MVP subset of shared/a2ui/catalog.json."""
    return A2UICatalog.from_subset()
