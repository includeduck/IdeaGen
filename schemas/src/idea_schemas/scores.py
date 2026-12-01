"""Dimension score produced by an M9 scorer using M10 (guide §2.2)."""

from __future__ import annotations

from typing import Self

from pydantic import Field, model_validator

from .common import Confidence, Contract, Dimension, EvidenceId, Score0to5, VersionTag


class DimensionScore(Contract):
    dimension: Dimension
    score: Score0to5 | None
    """``None`` only when ``abstained`` is true."""
    confidence: Confidence
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    features: dict[str, float] = Field(
        default_factory=dict, description="Numbers computed in code from the KB"
    )
    reason: str = ""
    rubric_version: VersionTag
    model: str
    abstained: bool = False
    abstain_reason: str | None = None

    @model_validator(mode="after")
    def _evidence_rule(self) -> Self:
        """Every score cites evidence ids, otherwise the scorer abstains (brief M9)."""
        if self.abstained:
            if self.score is not None:
                raise ValueError("an abstained score must have score=None")
            if self.confidence != 0.0:
                raise ValueError("an abstained score must have confidence=0")
            if not self.abstain_reason:
                raise ValueError("an abstained score must say why (abstain_reason)")
        else:
            if self.score is None:
                raise ValueError("score is required unless abstained=true")
            if not self.evidence_ids:
                raise ValueError("a score must cite at least one evidence id, or abstain")
        return self
