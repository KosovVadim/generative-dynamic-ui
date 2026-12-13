"""A short plan and one question the user can answer in the current task."""

from pydantic import BaseModel, ConfigDict, Field


class Clarification(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    plan: str = Field(min_length=1, max_length=400)
    question: str = Field(min_length=1, max_length=300)

    def as_answer(self) -> str:
        return f"{self.plan}\n\n{self.question}"
