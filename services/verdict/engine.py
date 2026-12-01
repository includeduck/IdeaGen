"""Initial, deterministic M11 verdict core.

This module contains internal domain objects only. It does not define the
service's JSON, HTTP, or shared schema contract; wire this core to the frozen
project schemas after the pair confirms them.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isclose, isfinite
from typing import Mapping


DIMENSIONS = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
GATED_DIMENSIONS = DIMENSIONS[:5]

STARTING_T_GO = 70.0
STARTING_T_NO = 50.0
STARTING_FLOOR = 1.5


@dataclass(frozen=True)
class GateFacts:
    """Facts required to evaluate the four documented hard gates."""

    independent_sources: int
    platforms: int
    effort_fits_hours: bool
    risk_clear: bool
    duplicate_exists: bool


@dataclass(frozen=True)
class Thresholds:
    """Starting thresholds from Project.pdf §5.3."""

    t_go: float = STARTING_T_GO
    t_no: float = STARTING_T_NO
    floor: float = STARTING_FLOOR

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (self.t_go, self.t_no, self.floor)):
            raise ValueError("thresholds and floor must be finite numbers")
        if not 0 <= self.t_no < self.t_go <= 100:
            raise ValueError("thresholds must satisfy 0 <= T_no < T_go <= 100")
        if not 0 <= self.floor <= 5:
            raise ValueError("floor must be between 0 and 5")


@dataclass(frozen=True)
class GateResult:
    passed: bool
    reason: str


@dataclass(frozen=True)
class Decision:
    verdict: str
    weighted_score: float | None
    gates: Mapping[str, GateResult]
    weakest_dimension: str | None
    reason: str


def weighted_score(
    scores: Mapping[str, float], weights: Mapping[str, float]
) -> float:
    """Return the weighted 0–100 score for six 0–5 dimensions."""

    if set(scores) != set(DIMENSIONS):
        missing = sorted(set(DIMENSIONS) - set(scores))
        extra = sorted(set(scores) - set(DIMENSIONS))
        raise ValueError(f"scores must contain exactly six dimensions; missing={missing}, extra={extra}")
    if set(weights) != set(DIMENSIONS):
        missing = sorted(set(DIMENSIONS) - set(weights))
        extra = sorted(set(weights) - set(DIMENSIONS))
        raise ValueError(f"weights must contain exactly six dimensions; missing={missing}, extra={extra}")

    for dimension, score in scores.items():
        if not isfinite(score) or not 0 <= score <= 5:
            raise ValueError(f"score for {dimension} must be between 0 and 5")
    for dimension, weight in weights.items():
        if not isfinite(weight) or weight < 0:
            raise ValueError(f"weight for {dimension} must be finite and nonnegative")
    if not isclose(sum(weights.values()), 100, rel_tol=0, abs_tol=1e-9):
        raise ValueError("weights must sum to 100")

    return sum(weights[name] * scores[name] for name in DIMENSIONS) / 5


def evaluate(
    facts: GateFacts,
    scores: Mapping[str, float],
    weights: Mapping[str, float],
    thresholds: Thresholds = Thresholds(),
) -> Decision:
    """Apply hard gates first, then the documented weighted thresholds.

    This initial core intentionally omits confidence, challenge, sensitivity,
    and what-if behavior, which are scheduled for the next implementation day.
    """

    score = weighted_score(scores, weights)
    if facts.independent_sources < 0 or facts.platforms < 0:
        raise ValueError("evidence source and platform counts cannot be negative")

    differentiation_ok = scores["differentiation"] >= 3
    gates = {
        "evidence": GateResult(
            passed=facts.independent_sources >= 3 and facts.platforms >= 2,
            reason="at least 3 independent sources across 2 platforms are required",
        ),
        "feasibility": GateResult(
            passed=facts.effort_fits_hours,
            reason="estimated build effort must fit the student's available hours",
        ),
        "risk": GateResult(
            passed=facts.risk_clear,
            reason="no legal or safety blocker may remain",
        ),
        "duplicate": GateResult(
            passed=not facts.duplicate_exists or differentiation_ok,
            reason="a same-user duplicate fails unless differentiation is at least 3",
        ),
    }

    for name, result in gates.items():
        if not result.passed:
            if name == "evidence":
                return Decision("INSUFFICIENT_EVIDENCE", None, gates, None, result.reason)
            return Decision("NO-GO", None, gates, None, result.reason)

    weakest = min(GATED_DIMENSIONS, key=lambda name: scores[name])
    floor_breached = any(scores[name] < thresholds.floor for name in GATED_DIMENSIONS)
    if score < thresholds.t_no:
        verdict = "NO-GO"
        reason = "weighted score is below T_no"
    elif score < thresholds.t_go or floor_breached:
        verdict = "PIVOT"
        reason = "weighted score is below T_go or a gated dimension is below the floor"
    else:
        verdict = "GO"
        reason = "weighted score meets T_go and no gated dimension is below the floor"

    return Decision(verdict, score, gates, weakest if verdict == "PIVOT" else None, reason)
