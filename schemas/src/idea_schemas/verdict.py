"""M11 Verdict Engine contracts: config, request and the verdict itself (guide 2.3, brief 5).

The verdict is computed by plain, deterministic code in M11. No language model ever
produces or adjusts any field of :class:`Verdict`.
"""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import Field, field_validator, model_validator

from .common import (
    Confidence,
    Contract,
    Dimension,
    EvidenceId,
    Gate,
    GateStatus,
    Goal,
    IdeaId,
    NonNegFloat,
    RunId,
    Score0to5,
    Stability,
    VerdictLabel,
    VersionTag,
)
from .profile import StudentProfile
from .scores import DimensionScore

Weights = dict[Dimension, NonNegFloat]
"""Weight per dimension. Must cover all six dimensions and add up to 100."""


def check_weights(w: Weights) -> Weights:
    missing = set(Dimension) - set(w)
    if missing:
        raise ValueError(f"weights missing dimensions: {sorted(missing)}")
    total = sum(w.values())
    if abs(total - 100.0) > 1e-6:
        raise ValueError(f"weights must add up to 100, got {total}")
    return w


# ---------------------------------------------------------------- config (ConfigMap)


class Thresholds(Contract):
    T_go: Annotated[float, Field(ge=0, le=100)] = 70.0
    T_no: Annotated[float, Field(ge=0, le=100)] = 50.0
    floor: Score0to5 = 1.5

    @model_validator(mode="after")
    def _order(self) -> Self:
        if self.T_no >= self.T_go:
            raise ValueError("T_no must be below T_go")
        return self


class GateConfig(Contract):
    min_sources: Annotated[int, Field(ge=1)] = 3
    min_platforms: Annotated[int, Field(ge=1)] = 2
    duplicate_min_differentiation: Score0to5 = 3.0
    """A duplicate is allowed when Differentiation is at least this."""


class ConfidenceConfig(Contract):
    """confidence = dim_weight * mean(dim conf) + source_weight * min(1, sources / saturation)"""

    dim_weight: Confidence = 0.7
    source_weight: Confidence = 0.3
    source_saturation: Annotated[int, Field(ge=1)] = 5
    min_confidence: Confidence = 0.5


class ChallengeConfig(Contract):
    score_penalty: NonNegFloat = 0.5
    max_score_penalty: NonNegFloat = 1.0
    confidence_penalty: NonNegFloat = 0.1


class SensitivityConfig(Contract):
    weight_shift: Annotated[float, Field(gt=0, lt=1)] = 0.2
    """Each weight is moved up and down by this fraction of itself; the difference is
    shared among the other weights in proportion to their size."""
    score_shift: Annotated[float, Field(gt=0, le=5)] = 1.0
    """The least confident score is moved up and down by this many points (clamped 0..5)."""


class WhatIfConfig(Contract):
    step: Annotated[float, Field(gt=0, le=5)] = 0.5
    max_suggestions: Annotated[int, Field(ge=1)] = 3


class VerdictConfig(Contract):
    """Everything M11 needs besides the request. Lives in ``config/verdict.yaml`` and the
    ``verdict-config`` ConfigMap. Any change is a new ``version`` and a new evaluation."""

    version: VersionTag
    weights: dict[Goal, Weights]
    thresholds: Thresholds = Field(default_factory=Thresholds)
    gates: GateConfig = Field(default_factory=GateConfig)
    confidence: ConfidenceConfig = Field(default_factory=ConfidenceConfig)
    challenge: ChallengeConfig = Field(default_factory=ChallengeConfig)
    sensitivity: SensitivityConfig = Field(default_factory=SensitivityConfig)
    whatif: WhatIfConfig = Field(default_factory=WhatIfConfig)

    @field_validator("weights")
    @classmethod
    def _weights(cls, v: dict[Goal, Weights]) -> dict[Goal, Weights]:
        missing = set(Goal) - set(v)
        if missing:
            raise ValueError(f"weight presets missing for goals: {sorted(missing)}")
        for w in v.values():
            check_weights(w)
        return v


# ---------------------------------------------------------------- request


class GateInputs(Contract):
    """Facts the gates need, gathered by M3 from M6/M9 before calling M11."""

    n_sources: Annotated[int, Field(ge=0, description="Independent sources (distinct cards)")]
    n_platforms: Annotated[int, Field(ge=0, description="Distinct platforms among them")]
    estimated_build_hours: NonNegFloat
    risk_blockers: list[str] = Field(
        default_factory=list, description="Legal or safety blockers; any entry fails the gate"
    )
    duplicate_of: str | None = Field(
        default=None,
        description="Existing product with the same core features for the same user",
    )
    duplicate_evidence_ids: list[EvidenceId] = Field(default_factory=list)


class AcceptedObjection(Contract):
    """A Skeptic objection the Critic (M12) accepted as evidence-backed."""

    dimension: Dimension
    claim: str
    evidence_ids: Annotated[list[EvidenceId], Field(min_length=1)]


class VerdictRequest(Contract):
    """``POST /verdict`` on M11."""

    idea_id: IdeaId
    version: Annotated[int, Field(ge=1)]
    run_id: RunId
    profile: StudentProfile
    scores: Annotated[list[DimensionScore], Field(min_length=6, max_length=6)]
    gate_inputs: GateInputs
    accepted_objections: list[AcceptedObjection] = Field(default_factory=list)
    weights_override: Weights | None = None
    """Student-adjusted weights; when absent the goal preset from the config is used."""
    rubrics_version: str = "r1"

    @field_validator("scores")
    @classmethod
    def _six_unique(cls, v: list[DimensionScore]) -> list[DimensionScore]:
        dims = [s.dimension for s in v]
        if len(set(dims)) != 6 or set(dims) != set(Dimension):
            raise ValueError("scores must contain each of the six dimensions exactly once")
        return v

    @field_validator("weights_override")
    @classmethod
    def _weights(cls, v: Weights | None) -> Weights | None:
        return None if v is None else check_weights(v)


class ScoreChange(Contract):
    dimension: Dimension
    new_score: Score0to5
    description: str = ""
    """Plain-language change that would justify the new score, e.g. "narrow to X segment"."""


class WhatIfRequest(Contract):
    """``POST /whatif`` on M11: recompute the verdict with hypothetical score changes."""

    base: VerdictRequest
    changes: Annotated[list[ScoreChange], Field(min_length=1)]


# ---------------------------------------------------------------- verdict


class GateResult(Contract):
    status: GateStatus
    detail: str = ""
    """On failure: what was missing / the hours gap / the blocker / the product named."""


class WhatWouldMakeGo(Contract):
    change: str
    dimension: Dimension | None = None
    from_score: Score0to5 | None = None
    to_score: Score0to5 | None = None
    new_score: Annotated[float, Field(ge=0, le=100)] | None = None
    new_verdict: VerdictLabel
    new_stability: Stability | None = None


class SensitivityRun(Contract):
    description: str
    """e.g. "feasibility weight 25 -> 20" or "competition score 2.0 -> 3.0"."""
    new_score: float
    new_verdict: VerdictLabel


class Sensitivity(Contract):
    runs: Annotated[int, Field(ge=0)]
    flipped: Annotated[int, Field(ge=0)]
    flips: list[SensitivityRun] = Field(default_factory=list)
    """Only the runs that changed the verdict."""


class VerdictVersions(Contract):
    engine: str
    rubrics: str
    profile_weights: str
    config: VersionTag


class Verdict(Contract):
    """Output of M11 and the content of the verdict card (U6)."""

    idea_id: IdeaId
    version: Annotated[int, Field(ge=1)]
    run_id: RunId
    verdict: VerdictLabel
    stability: Stability | None
    """``None`` when the verdict was decided by a gate or by low confidence."""
    score: Annotated[float, Field(ge=0, le=100)] | None
    """Weighted score 0-100. ``None`` when a gate failed (only ideas that pass every gate
    are scored)."""
    confidence: Confidence
    gates: dict[Gate, GateResult]
    deciding_gate: Gate | None = None
    weights: Weights
    thresholds: Thresholds
    scores: list[DimensionScore]
    """Scores after accepted challenge penalties were applied."""
    weakest_dimension: Dimension | None = None
    what_would_make_go: list[WhatWouldMakeGo] = Field(default_factory=list)
    sensitivity: Sensitivity | None = None
    missing: list[str] = Field(default_factory=list)
    """For INSUFFICIENT_EVIDENCE: what was missing (U10). The card never guesses."""
    reasons: list[str] = Field(default_factory=list)
    """Ordered, human-readable steps the engine took, for the card and the trace."""
    versions: VerdictVersions
