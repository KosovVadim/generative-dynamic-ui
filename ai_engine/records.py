"""Compile a flat record schema into an editable A2UI surface."""
import re
from typing import Literal

from pydantic import BaseModel, Field, StrictFloat, StrictInt, model_validator


def mcp_candidate(request):
    """Only the current user message can opt a fresh workspace into the adapter."""
    if request.current_ui_spec is not None:
        return False
    query = request.query.casefold()
    name = r"\b(?:mcp|model context protocol)\b"
    if not re.search(name, query):
        return False
    negative = r"\b(?:без|не|никакого|исключи|отключи|without|no|not|disable|exclude|don't)\b"
    return not (re.search(negative + r"[^.!?;]{0,45}" + name, query)
                or re.search(name + r"\s+(?:не\b|отключ|off\b|disabled\b)", query))


class Column(BaseModel, extra="forbid", str_strip_whitespace=True):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    label: str = Field(min_length=1, max_length=60)
    format: Literal["text", "number"]


class RecordSchema(BaseModel):
    fields: list[Column] = Field(min_length=1, max_length=10)

    rows: list[dict[str, str | StrictInt | StrictFloat]] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def distinct(self):
        keys = {c.key for c in self.fields}
        if len(keys) != len(self.fields) or keys & {"id", "constructor", "prototype"}:
            raise ValueError("Duplicate or reserved field")
        for row in self.rows:
            if set(row) != keys:
                raise ValueError("Seed fields must match the declared schema")
            for c in self.fields:
                if (c.format == "text") != isinstance(row[c.key], str):
                    raise ValueError("Seed type mismatch")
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
                       dataModel={"user": {"records": [dict(row, id=f"seed{i}") for i, row in enumerate(self.rows)]}})
        return dict(messages=[dict(version="1.0", createSurface=surface)], summary="", citations=[])
