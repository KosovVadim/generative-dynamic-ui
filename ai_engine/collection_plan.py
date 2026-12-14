"""Compile grouped choices into shared A2UI state without model-authored references."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Price = Annotated[float, Field(ge=0, le=999999, allow_inf_nan=False)]
Text = Annotated[str, Field(min_length=1, max_length=160)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Choice(Record):
    title: Text
    selected: bool
    category: Text | None = None
    description: Text | None = None
    price: Price | None = None
    mediaId: str | None = Field(default=None, min_length=1, max_length=128)


class Slot(Record):
    title: Text
    choices: list[Choice] = Field(default_factory=list, max_length=200)


class Group(Record):
    label: Text
    slots: list[Slot] = Field(min_length=1, max_length=60)
    rate: Price | None = None
    reserve: Text | None = None


def compile_state(groups: list[Group]) -> dict:
    if not 1 <= len(groups) <= 30:
        raise ValueError("Expected 1..30 groups")
    records, items = [], []
    for i, group in enumerate(groups):
        gid = f"g{i}"
        slots = []
        for j, slot in enumerate(group.slots):
            selected = []
            for choice in slot.choices:
                if len(items) >= 200:
                    raise ValueError("Too many choices")
                key = f"v{len(items)}"
                items.append(dict(id=key, group=gid, **choice.model_dump(exclude={"selected"}, exclude_none=True)))
                if choice.selected:
                    selected.append(key)
            slots.append(dict(id=f"{gid}d{j}", title=slot.title, itemIds=selected))
        if group.reserve:
            if len(slots) >= 60:
                raise ValueError("No room for reserve slot")
            slots.append(dict(id=f"{gid}extra", title=group.reserve, itemIds=[]))
        record = dict(id=gid, label=group.label, length=len(group.slots), slots=slots)
        if group.rate is not None:
            record["rate"] = group.rate
        records.append(record)
    return dict(fixed=dict(items=items), user=dict(selection="g0", plan=dict(groups=records)))


def bindings():
    return {"collection": {"@path": "/user/plan"}, "items": {"@path": "/fixed/items"}}


class CollectionPlan(Record):
    groups: list[Group] = Field(min_length=1, max_length=30)
    title: Text
    unit: Text
    currency: str = Field(min_length=1, max_length=6)
    views: list[Literal["gallery", "editor", "total"]] = Field(min_length=1, max_length=3)

    def compile(self, catalog_id: str) -> dict:
        state = compile_state(self.groups)
        if len(set(self.views)) != len(self.views) or set(self.views) == {"total"}:
            raise ValueError("Expected distinct views including an interactive view")
        shared = bindings()
        components = [dict(id="root", component="Layout", mode="stack", gap="section", children=self.views)]
        for view in self.views:
            if view == "gallery":
                node = dict(component="ItemGallery", **shared, selectedId={"@path": "/user/selection"},
                            title=self.title, currency=self.currency, unit=self.unit)
            elif view == "editor":
                node = dict(component="SlotEditor", **shared, unit=self.unit)
            else:
                node = dict(component="Typography", variant="accent", text={
                    "@call": "collectionLabel", "args": dict(**shared, kind="total", unit=self.currency)})
            components.append(dict(id=view, **node))
        surface = dict(surfaceId="plan", catalogId=catalog_id, components=components, dataModel=state)
        return dict(messages=[{"version": "1.0", "createSurface": surface}], summary="", citations=[])
