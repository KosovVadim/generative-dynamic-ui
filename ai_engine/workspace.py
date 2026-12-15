"""Model-facing descriptions of interactions. Only the host writes IDs and data paths."""
import math
import os
from typing import Literal

from pydantic import Field

from ai_engine.collection_plan import Choice, CollectionPlan, Group, Record, Slot, Text
from ai_engine.prompts.ui_generator import PRODUCT_BRIEF
from ai_engine import program
from ai_engine.records import Column, RecordSchema

ROUTING = """
Keep domain for the topic. Independently choose the REQUIRED interaction field by supported mechanics.
For numeric tasks list every requested result in parameters.outputs using ONLY these codes: total, line_total, remaining, share, ratio, percentage, conversion, other. Include derived results even if reducible to an equivalent total. A per-unit limit on a shared total requires share. Converting the limit alone loses the requested result.
First identify every required effect. Choose a format only if it supports ALL effects. Set parameters.custom_logic=true and use program if a matrix or estimate needs a derived result beyond its built-in operations. Examples include division across participants, percentages, unit conversions, dependent quantities and conditional adjustments. Preserve the exact denominator and limit scope in constraints.
For domain overnight_itinerary choose direct.
- program: custom JavaScript inside an isolated CodeBlock. Use for direct manipulation, spatial editors, interactive diagrams and workflows: boards with movable cards, state transitions, answer checks, conditional writes, validation, history or automatic comparisons. These take precedence over matrix. Keep simple line totals and travel in their existing modes. A limit is not an unsupported formula.
- spatial: when the alternatives are actual places, destinations, venues or other objects with relevant locations. Always prefer spatial for "where to go", even without a map request. Full overnight itineraries still use overnight_itinerary.
- curate: explore non-spatial alternatives or subjects with reasons, compare and select related options into an ordered shortlist or plan.
- calculation: line items with editable quantities and unit prices, subtotal and total against an optional limit. For estimates, invoices, supplies or other quantity × value rollups. No arbitrary formulas.
- matrix: simple spreadsheet-like records or checklists. Avoid for staged workflows or custom actions. Supports add/delete and local edits. Do not use when formulas, external execution or other specialized controls are essential.
When asked to prepare examples or exercises, choose representative content yourself unless user input is indispensable. Otherwise keep the best existing domain. Do not override explicit MCP. Keep intent specific, including the useful result before interaction.
For workflows, capture existing records and their current stages in parameters. Resolve shorthand from the task: "Alpha in review, Beta in drafts" identifies two named items even without quotes. A team, role or category breakdown requires evidence. Never turn item names into column subtitles.
"""


def enabled():
    return os.getenv("FORMA_COMPACT_PLANS", "1") == "1"


class Place(Record):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    article: str = Field(min_length=1, max_length=80, pattern=r"^[^|/]+$")


class Option(Record):
    title: Text
    description: Text
    category: Text
    selected: bool
    price: float | None = Field(ge=0, le=999999)
    article: str | None = Field(max_length=80, pattern=r"^[^|/]+$")


class Section(Record):
    label: Text
    reason: Text
    location: Place | None
    article: str | None = Field(max_length=80, pattern=r"^[^|/:?#]+$")
    options: list[Option] = Field(min_length=1, max_length=10)


def asset(place, article):
    if not place:
        return f"wiki|subject||{article.strip()}"
    return f"wiki|{place.lat:.3f}|{place.lon:.3f}|{article.strip()}"


View = Literal["covers", "map", "gallery", "editor", "total"]


class Band(Record):
    mode: Literal["stack", "split", "grid"]
    surface: Literal["plain", "paper", "tint"]
    gap: Literal["small", "normal", "large"]
    blocks: list[View] = Field(min_length=1, max_length=5)


class Curation(Record):
    title: Text
    unit: Text
    currency: str = Field(min_length=1, max_length=6)
    views: list[Band] = Field(min_length=1, max_length=5)
    sections: list[Section] = Field(min_length=1, max_length=8)
    guide: str = Field(max_length=72)

    def compile(self, catalog_id):
        groups, markers = [], []
        for i, section in enumerate(self.sections):
            place = section.location
            if place:
                markers.append(dict(id=f"g{i}", label=section.label, position=dict(lat=place.lat, lon=place.lon)))
            choices = [Choice(**o.model_dump(exclude={"article"}),
                              mediaId=asset(place, o.article) if o.article else None)
                       for o in section.options]
            groups.append(Group(label=section.label, slots=[Slot(title=section.label, choices=choices)]))
        # Preserve first placement, including when an incomplete preview lacks a later marker.
        available = {"covers", "gallery", "editor"}
        if markers:
            available.add("map")
        if any(o.price is not None for section in self.sections for o in section.options):
            available.add("total")
        bands, views = [], []
        for band in self.views:
            blocks = []
            for block in band.blocks:
                if block in available and block not in views:
                    views.append(block)
                    blocks.append(block)
            if blocks:
                bands.append((band, blocks))
        for required in ("covers", "map", "gallery"):
            if required in available and required not in views:
                views.append(required)
                bands.append((None, [required]))
        plan = CollectionPlan(groups=groups, title=self.title, unit=self.unit, currency=self.currency,
                              views=[v for v in views if v not in ("covers", "map")])
        result = plan.compile(catalog_id)
        surface = result["messages"][0]["createSurface"]
        surface["dataModel"]["user"]["plan"]["reorderGroups"] = True
        nodes = surface["components"]
        fixed = surface["dataModel"]["fixed"]
        root = nodes[0]["children"] = []
        selection = {"@path": "/user/selection"}

        def add(key, kind, **props):
            nodes.append(dict(id=key, component=kind, **props))
            return key

        pairs = []
        add("covers", "Layout", mode="stack", children=pairs)
        end = 0
        for i, section in enumerate(self.sections):
            if i == end:
                row = []
                remaining = len(groups) - i
                size = 3 if remaining == 3 else min(2, remaining)
                end += size
                mode = "grid" if size > 1 else "stack"
                pairs.append(add(f"row{i}", "Layout", mode=mode, children=row))
            children = []
            row.append(add(f"entry{i}", "Layout", mode="stack", gap="small", children=children))
            place = section.location
            if place or section.article:
                children.append(add(f"tile{i}", "MediaTile", title=section.label,
                                    asset=asset(place, place.article if place else section.article), value=f"g{i}",
                                    selectedId=selection, jumpTo="details"))
            else:
                children.append(add(f"name{i}", "Typography", variant="heading", text=section.label))
            children.append(add(f"reason{i}", "Typography", variant="body", text=section.reason))
        add("details", "Layout", mode="stack", children=["gallery"])
        for index, (band, blocks) in enumerate(bands):
            children = ["details" if key == "gallery" else key for key in blocks]
            if band is None or (len(children) == 1 and band.surface == "plain"):
                root.extend(children)
                continue
            mode = band.mode if len(children) > 1 else "stack"
            if mode == "split" and len(children) > 2:
                mode = "stack"
            root.append(add(f"band{index}", "Layout", mode=mode, children=children,
                            surface=band.surface, gap=band.gap))
        if markers:
            fixed["markers"] = markers
            add("map", "Map", markers={"@path": "/fixed/markers"}, selectedId=selection)
        if self.guide:
            fixed["guide"] = dict(target="gallery", text=self.guide)
        return result


class LocatedSection(Section):
    location: Place


class Area(Record):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_km: float = Field(gt=0, le=500)

    def includes(self, place):
        lat1, lat2 = map(math.radians, (self.lat, place.lat))
        dlon = math.radians(place.lon - self.lon)
        hav = math.sin((lat2 - lat1) / 2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2)**2
        return 12742 * math.asin(math.sqrt(min(1, hav))) <= self.radius_km


class Scope(Record):
    area: Area | None = Field(description="Single-city requests only: city centre and realistic city radius in km. Null for multiple cities or regional exploration.")


class Spatial(Curation, Scope):
    sections: list[LocatedSection] = Field(min_length=1, max_length=8)

    def compile(self, catalog_id):
        if self.area is None:
            return super().compile(catalog_id)
        local = [s for s in self.sections if self.area.includes(s.location)]
        if not local:
            raise ValueError("No candidates in the requested area")
        return Curation.compile(self.model_copy(update={"sections": local}), catalog_id)


class FieldSpec(Record):
    label: str = Field(min_length=1, max_length=60)
    kind: Literal["text", "number", "boolean", "resource", "start", "end"]


class Matrix(Record):
    columns: list[FieldSpec] = Field(min_length=1, max_length=10)
    rows: list[list[str]] = Field(max_length=50)
    guide: str = Field(max_length=72)

    def compile(self, catalog_id):
        fields = [Column(key=f"c{i}", label=c.label, format="number" if c.kind == "number" else "text")
                  for i, c in enumerate(self.columns)]
        kinds = [c.kind for c in self.columns]
        roles = ("resource", "start", "end")
        if any(r in kinds for r in roles) and any(kinds.count(r) != 1 for r in roles):
            raise ValueError("Expected one resource, start and end")
        rows = []
        for values in self.rows:
            row = {}
            for c, field, value in zip(self.columns, fields, values, strict=True):
                if c.kind == "boolean" and value.lower() not in ("true", "false"):
                    raise ValueError("Boolean cell")
                if c.kind == "number" and not math.isfinite(float(value)):
                    raise ValueError("Non-finite cell")
                row[field.key] = float(value) if c.kind == "number" else value
            rows.append(row)
        result = RecordSchema(fields=fields, rows=rows).compile(catalog_id)
        surface = result["messages"][0]["createSurface"]
        surface["surfaceId"] = "matrix"
        grid = surface["components"][0]
        grid["id"] = "grid"
        surface["components"].insert(0, dict(id="root", component="Layout", mode="stack", children=["grid"]))
        fixed = surface["dataModel"]["fixed"] = dict(columns=grid.pop("columns"))
        grid["columns"] = {"@path": "/fixed/columns"}
        for spec, col in zip(self.columns, fixed["columns"], strict=True):
            key = col["key"]
            if spec.kind in roles:
                col["intervalRole"] = spec.kind
            if spec.kind == "boolean":
                col["format"] = "boolean"
                grid["addAction"]["functionCall"]["args"]["item"][key] = False
                for row in surface["dataModel"]["user"]["records"]:
                    row[key] = row[key].lower() == "true"
        if self.guide:
            fixed["guide"] = dict(target="grid", text=self.guide)
        return result


class Line(Record):
    label: Text
    quantity: float = Field(gt=0, le=1e9, allow_inf_nan=False)
    unit: Text
    value: float = Field(ge=0, le=1e9, allow_inf_nan=False)


class Calculation(Record):
    unit: str = Field(min_length=1, max_length=12)
    limit: float | None = Field(ge=0, le=1e15, allow_inf_nan=False)
    lines: list[Line] = Field(min_length=1, max_length=50)
    guide: str = Field(max_length=72)

    def compile(self, catalog_id):
        labels = ["Позиция", "Количество", "Ед.", "За единицу"]
        plan = Matrix(columns=[FieldSpec(label=label, kind="number" if i in (1, 3) else "text")
                               for i, label in enumerate(labels)],
                      rows=[[x.label, str(x.quantity), x.unit, str(x.value)] for x in self.lines],
                      guide=self.guide)
        result = plan.compile(catalog_id)
        columns = result["messages"][0]["createSurface"]["dataModel"]["fixed"]["columns"]
        columns[1]["factor"] = "quantity"
        columns[3].update(factor="value", resultUnit=self.unit)
        if self.limit is not None:
            columns[3]["limit"] = self.limit
        return result


TYPES = {"program": program.Program, "calculation": Calculation, "spatial": Spatial, "curate": Curation, "matrix": Matrix}
REQUIRED = {"program": {"CodeBlock"}, "curate": {"Layout", "Typography", "MediaTile", "Map", "SlotEditor", "ItemGallery"},
            "matrix": {"Layout", "EditableDataGrid"}}


REQUIRED["calculation"] = REQUIRED["matrix"]
REQUIRED["spatial"] = REQUIRED["curate"]


def select(request, analysis, catalog):
    name = analysis.interaction
    outputs = analysis.parameters.get("outputs")
    derived = isinstance(outputs, list) and any(
        result not in ("total", "line_total", "remaining") for result in outputs
    )
    if name in ("calculation", "matrix") and (analysis.parameters.get("custom_logic") is True or derived):
        name = "program"
    if (enabled() and not request.current_ui_spec and not analysis.needs_flights_tool
            and name in TYPES and REQUIRED[name] <= catalog.components.keys()
            and ({"collectionLabel"} if name in ("spatial", "curate") else {"appendItem", "removeItem"}) <= catalog.functions.keys()):
        return TYPES[name]


def instructions(model):
    if model is program.Program:
        return PRODUCT_BRIEF + "\n\n" + program.INSTRUCTIONS
    product = PRODUCT_BRIEF + "\n"
    if model is Calculation:
        return product + """
Return only a compact line-item plan. Include all items. Quantity times per-unit value determines row totals.
Use one result unit for the whole plan. Limit is the explicit cap or null. Keep estimates identified.
A short localized guide describes changing quantity or price. The only outputs are row totals, grand total and difference from a limit on that grand total. Never output code or URLs."""
    return product + """
Return ONLY the supplied compact plan JSON. The host builds all UI, links and actions. Localize even short labels.
Guide is a short hint about one supported action or empty. No code or URLs.
""" + ("""
Each section is ONE named candidate the person can choose, with a concrete reason and trade-off specific to their request.
Never group candidates by theme, mood, criterion or duration. Never add an advice section.
When comparing locations, each section label names one specific place, location is that exact place.
Respect hard geographic constraints. For a single city include only places INSIDE its boundaries.
No nearby towns, even if thematically ideal. Set area for a single city, never for a country or multiple cities.
Options are individual nearby experiences within that place, not alternative destinations.
For a recommendation lead with your strongest pick. Give concrete details and disadvantages. Avoid slogans.
Guide can mention picking an option to add it to the list. No automatic comparison or filtering claims.
For geographic subjects include real coordinates and exact English Wikipedia article titles for photos,
including landmarks in options. For places use location.article, section.article null.
For a public physical subject without coordinates, set location null and section.article to the exact
English Wikipedia title of the object for its photo. Use option.article only for specific pictured objects.
Never send private names, addresses, user text or unknown article titles. Use null for those. Include 2-4 useful options per section.
Select a thoughtful starting subset. The user can add/remove options within each section and reorder.
Compose views as ordered bands of blocks. Use covers and gallery once, map for locations.
Use split for related panes such as map and gallery on desktop, stack for a reading sequence,
grid for peers. Keep covers full width. Paper or tint groups a decision. Avoid nested decoration.
Include editor only for a user-managed ordered plan or list. Without editor, choices toggle in gallery only.
Use total only for meaningful prices. Unknown prices null. Unit labels the ordered sections. Title labels gallery.
""" if issubclass(model, Curation) else """
All rows are ordered arrays of strings, one cell per column. For repeat runs use adjacent boolean columns per version
and notes or results as needed. Boolean strings true/false only. Numeric strings must be finite decimals.
For scheduling use exactly one resource, start and end column each, HH:MM same day, plus descriptive columns.
Overlapping times for the same resource highlight automatically. Otherwise omit all three roles.
Cells editable, add and remove available. Never claim execution or automated scoring. Label example data.
""")


def preview(model, data, catalog_id):
    if model is program.Program:
        # Only closed data items are eligible. Never include guest code in a preview.
        items = data.get("opening")
        if not isinstance(items, list) or not items or len(items) > 6:
            return None
        if not all(isinstance(t, str) and t.strip() and len(t) <= 140 for t in items):
            return None
        nodes = [dict(id=f"item{i}", component="Typography", variant="body", text=t)
                 for i, t in enumerate(items)]
        root = dict(id="root", component="Layout", mode="stack", children=[n["id"] for n in nodes])
        return dict(version="1.0", createSurface=dict(surfaceId="app", catalogId=catalog_id,
                    components=[root, *nodes], dataModel={"user": {}}))
    field = "sections" if issubclass(model, Curation) else "lines" if model is Calculation else "rows"
    parts = list(data.get(field, []))
    while parts:
        try:
            return model.model_validate({**data, field: parts, "guide": ""}).compile(catalog_id)["messages"][0]
        except ValueError:
            parts.pop()
    return None
