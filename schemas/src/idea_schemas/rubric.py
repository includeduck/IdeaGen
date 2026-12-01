"""Rubric file format, one versioned YAML per dimension in ``rubrics/`` (guide 10)."""

from __future__ import annotations

from typing import Annotated, Any, Self

from pydantic import Field, model_validator

from .common import Contract, Dimension


class RubricExample(Contract):
    input: str
    expected: dict[str, Any]
    """At least ``score`` and ``evidence_ids``."""


class Rubric(Contract):
    dimension: Dimension
    version: Annotated[int, Field(ge=1)]
    scale: str = "0-5"
    anchors: dict[int, str]
    """Anchor text for every integer score 0..5."""
    features: list[str] = Field(default_factory=list)
    output_schema: str = "score, confidence, evidence_ids, reason"
    examples: list[RubricExample] = Field(default_factory=list)

    @property
    def tag(self) -> str:
        """Version tag used in scores and traces, e.g. ``demand_pain@v3``."""
        return f"{self.dimension.value}@v{self.version}"

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if set(self.anchors) != {0, 1, 2, 3, 4, 5}:
            raise ValueError("anchors must define every score 0, 1, 2, 3, 4 and 5")
        levels = {int(e.expected.get("score", -1)) for e in self.examples}
        if not {0, 1, 2, 3, 4, 5} <= levels:
            raise ValueError("need at least one worked example per score level 0..5")
        return self
