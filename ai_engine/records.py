"""Compile a flat record schema into an editable A2UI surface."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Column(BaseModel, extra="forbid", str_strip_whitespace=True):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    label: str = Field(min_length=1, max_length=60)
    format: Literal["text", "number"]


class RecordSchema(BaseModel):
    fields: list[Column] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def distinct(self):
        keys = {c.key for c in self.fields}
        if len(keys) != len(self.fields) or keys & {"id", "constructor", "prototype"}:
            raise ValueError("Duplicate or reserved field")
        return self

    def compile(self, catalog_id):
        path = "/user/records"
        item = {c.key: 0 if c.format == "number" else "" for c in self.fields}

        def action(name, **args):
            return {"functionCall": {"@call": name, "args": {"target": path, **args}}}

        grid = dict(id="root", component="EditableDataGrid", rows={"@path": path},
                    columns=[dict(**c.model_dump(), editable=True) for c in self.fields],
                    addAction=action("appendItem", item=item),
                    removeAction=action("removeItem", id={"@path": "id"}))
        surface = dict(surfaceId="records", catalogId=catalog_id, components=[grid],
                       dataModel={"user": {"records": []}})
        return dict(messages=[dict(version="1.0", createSurface=surface)], summary="", citations=[])
