"""A short plan and one question the user can answer in the current task."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class Clarification(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    plan: str = Field(min_length=1, max_length=400)
    question: str = Field(min_length=1, max_length=300)

    options: list[Annotated[str, Field(min_length=1, max_length=90)]] = Field(
        default_factory=list, max_length=6, exclude_if=lambda value: not value
    )
    multiple: bool = Field(default=False, exclude_if=lambda value: not value)

    def as_answer(self) -> str:
        return f"{self.plan}\n\n{self.question}"
