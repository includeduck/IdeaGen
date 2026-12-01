"""Deterministic M11 verdict engine, implemented against the frozen schemas."""

from __future__ import annotations

from dataclasses import dataclass

from idea_schemas import (
    FLOOR_DIMENSIONS,
    Dimension,
    Gate,
    GateResult,
    GateStatus,
    Sensitivity,
    SensitivityRun,
    Stability,
    Verdict,
    VerdictConfig,
    VerdictLabel,
    VerdictRequest,
    VerdictVersions,
    WhatIfRequest,
    WhatWouldMakeGo,
)
from idea_schemas.scores import DimensionScore
from idea_schemas.verdict import Weights

DIMENSIONS = tuple(Dimension)
GATE_ORDER = (Gate.EVIDENCE, Gate.FEASIBILITY, Gate.RISK, Gate.DUPLICATE)
ENGINE_VERSION = "m11@v1"


@dataclass(frozen=True)
class _CoreResult:
    scores: list[DimensionScore]
    weights: Weights
    gates: dict[Gate, GateResult]
    deciding_gate: Gate | None
    confidence: float
    score: float | None
    verdict: VerdictLabel
    weakest: Dimension | None
    stability: Stability | None
    sensitivity: Sensitivity | None
    missing: list[str]
    reasons: list[str]


def _weights(request: VerdictRequest, config: VerdictConfig) -> Weights:
    return request.weights_override or config.weights[request.profile.goal]


def _adjust_scores(request: VerdictRequest, config: VerdictConfig) -> list[DimensionScore]:
    objections: dict[Dimension, int] = {dimension: 0 for dimension in DIMENSIONS}
    for objection in request.accepted_objections:
        objections[objection.dimension] += 1

    adjusted: list[DimensionScore] = []
    for item in request.scores:
        count = objections[item.dimension]
        if item.abstained or count == 0:
            adjusted.append(item.model_copy(deep=True))
            continue
        assert item.score is not None
        score_penalty = min(
            config.challenge.max_score_penalty,
            config.challenge.score_penalty * count,
        )
        adjusted.append(
            item.model_copy(
                update={
                    "score": max(0.0, item.score - score_penalty),
                    "confidence": max(
                        0.0,
                        item.confidence - config.challenge.confidence_penalty * count,
                    ),
                },
                deep=True,
            )
        )
    return adjusted


def _confidence(scores: list[DimensionScore], sources: int, config: VerdictConfig) -> float:
    mean = sum(score.confidence for score in scores) / len(DIMENSIONS)
    source_coverage = min(1.0, sources / config.confidence.source_saturation)
    return config.confidence.dim_weight * mean + config.confidence.source_weight * source_coverage


def _gate_results(
    request: VerdictRequest,
    scores: list[DimensionScore],
    config: VerdictConfig,
) -> dict[Gate, GateResult]:
    facts = request.gate_inputs
    available = request.profile.available_hours
    by_dimension = {score.dimension: score for score in scores}
    differentiation = by_dimension[Dimension.DIFFERENTIATION]

    evidence_ok = (
        facts.n_sources >= config.gates.min_sources
        and facts.n_platforms >= config.gates.min_platforms
    )
    feasible = facts.estimated_build_hours <= available
    risk_clear = not facts.risk_blockers
    duplicate_ok = facts.duplicate_of is None or (
        not differentiation.abstained
        and differentiation.score is not None
        and differentiation.score >= config.gates.duplicate_min_differentiation
    )

    return {
        Gate.EVIDENCE: GateResult(
            status=GateStatus.PASS if evidence_ok else GateStatus.FAIL,
            detail=(
                f"Found {facts.n_sources} source(s) on {facts.n_platforms} platform(s); "
                f"need {config.gates.min_sources} sources on {config.gates.min_platforms} platforms"
                if not evidence_ok
                else ""
            ),
        ),
        Gate.FEASIBILITY: GateResult(
            status=GateStatus.PASS if feasible else GateStatus.FAIL,
            detail=(
                f"Needs {facts.estimated_build_hours:g} h, team has {available:g} h "
                f"({facts.estimated_build_hours - available:g} h short)"
                if not feasible
                else ""
            ),
        ),
        Gate.RISK: GateResult(
            status=GateStatus.PASS if risk_clear else GateStatus.FAIL,
            detail=("Blockers: " + "; ".join(facts.risk_blockers)) if not risk_clear else "",
        ),
        Gate.DUPLICATE: GateResult(
            status=GateStatus.PASS if duplicate_ok else GateStatus.FAIL,
            detail=(
                f"Existing product {facts.duplicate_of!r} is too similar; "
                f"differentiation must be at least {config.gates.duplicate_min_differentiation:g}"
                if not duplicate_ok
                else ""
            ),
        ),
    }


def _classify(
    scores: list[DimensionScore], weights: Weights, score: float, config: VerdictConfig
) -> tuple[VerdictLabel, Dimension | None]:
    by_dimension = {item.dimension: item for item in scores}
    breached = [
        dimension
        for dimension in FLOOR_DIMENSIONS
        if _numeric_score(by_dimension[dimension]) < config.thresholds.floor
    ]
    candidates = breached or list(DIMENSIONS)
    order = {dimension: index for index, dimension in enumerate(DIMENSIONS)}
    weakest = min(
        candidates,
        key=lambda dimension: (
            (by_dimension[dimension].score if by_dimension[dimension].score is not None else -1.0),
            -weights[dimension],
            order[dimension],
        ),
    )
    if score >= config.thresholds.T_go and not breached:
        verdict = VerdictLabel.GO
    elif score >= config.thresholds.T_no:
        verdict = VerdictLabel.PIVOT
    else:
        verdict = VerdictLabel.NO_GO
    return verdict, weakest


def _score(scores: list[DimensionScore], weights: Weights) -> float:
    by_dimension = {item.dimension: item for item in scores}
    return sum(weights[d] * _numeric_score(by_dimension[d]) for d in DIMENSIONS) / 5


def _numeric_score(item: DimensionScore) -> float:
    if item.score is None:
        raise ValueError("cannot calculate a weighted score when a dimension abstained")
    return item.score


def _suggestion_sort_key(item: WhatWouldMakeGo, weights: Weights) -> tuple[bool, float, float, int]:
    assert item.from_score is not None and item.to_score is not None
    assert item.dimension is not None
    return (
        item.new_stability != Stability.STABLE,
        item.to_score - item.from_score,
        -weights[item.dimension],
        DIMENSIONS.index(item.dimension),
    )


def _sensitivity(
    scores: list[DimensionScore],
    weights: Weights,
    base_verdict: VerdictLabel,
    config: VerdictConfig,
) -> Sensitivity:
    by_dimension = {item.dimension: item for item in scores}
    flips: list[SensitivityRun] = []
    runs = 0

    for dimension in DIMENSIONS:
        original = weights[dimension]
        for direction in (1, -1):
            runs += 1
            changed = original * (1 + direction * config.sensitivity.weight_shift)
            delta = changed - original
            other_total = 100 - original
            varied: Weights = {
                candidate: (
                    changed
                    if candidate == dimension
                    else weights[candidate] - delta * weights[candidate] / other_total
                )
                for candidate in DIMENSIONS
            }
            changed_score = _score(scores, varied)
            verdict, _ = _classify(scores, varied, changed_score, config)
            if verdict != base_verdict:
                flips.append(
                    SensitivityRun(
                        description=(f"{dimension.value} weight {original:g} -> {changed:g}"),
                        new_score=round(changed_score, 2),
                        new_verdict=verdict,
                    )
                )

    least_confident = min(DIMENSIONS, key=lambda d: by_dimension[d].confidence)
    original_score = _numeric_score(by_dimension[least_confident])
    for direction in (-1, 1):
        runs += 1
        changed_score_item = min(
            5.0,
            max(0.0, original_score + direction * config.sensitivity.score_shift),
        )
        changed_scores = [
            item.model_copy(update={"score": changed_score_item})
            if item.dimension == least_confident
            else item
            for item in scores
        ]
        changed_score = _score(changed_scores, weights)
        verdict, _ = _classify(changed_scores, weights, changed_score, config)
        if verdict != base_verdict:
            flips.append(
                SensitivityRun(
                    description=(
                        f"{least_confident.value} score {original_score:g} -> "
                        f"{changed_score_item:g} (least confident)"
                    ),
                    new_score=round(changed_score, 2),
                    new_verdict=verdict,
                )
            )

    return Sensitivity(runs=runs, flipped=len(flips), flips=flips)


def _core(
    request: VerdictRequest,
    config: VerdictConfig,
) -> _CoreResult:
    scores = _adjust_scores(request, config)
    weights = _weights(request, config)
    gates = _gate_results(request, scores, config)
    confidence = _confidence(scores, request.gate_inputs.n_sources, config)
    reasons: list[str] = []
    missing: list[str] = []

    deciding_gate = next(
        (gate for gate in GATE_ORDER if gates[gate].status == GateStatus.FAIL), None
    )
    if deciding_gate is not None:
        reasons.append(f"{deciding_gate.value.title()} gate failed: {gates[deciding_gate].detail}")
        if deciding_gate == Gate.EVIDENCE:
            # The contract does not expose platform identities, only counts.
            facts = request.gate_inputs
            if facts.n_sources < config.gates.min_sources:
                missing.append(
                    f"{config.gates.min_sources - facts.n_sources} more independent sources"
                )
            if facts.n_platforms < config.gates.min_platforms:
                missing.append("evidence from a second platform")
        return _CoreResult(
            scores,
            weights,
            gates,
            deciding_gate,
            confidence,
            None,
            VerdictLabel.INSUFFICIENT_EVIDENCE
            if deciding_gate == Gate.EVIDENCE
            else VerdictLabel.NO_GO,
            None,
            None,
            None,
            missing,
            reasons,
        )

    reasons.append("All four gates pass")
    abstained = [item for item in scores if item.abstained]
    if abstained:
        missing.extend(f"{item.dimension.value}: {item.abstain_reason}" for item in abstained)
        reasons.append("At least one dimension abstained; the engine does not guess")
        return _CoreResult(
            scores,
            weights,
            gates,
            None,
            confidence,
            None,
            VerdictLabel.INSUFFICIENT_EVIDENCE,
            None,
            None,
            None,
            missing,
            reasons,
        )

    weighted_score = _score(scores, weights)
    verdict, weakest = _classify(scores, weights, weighted_score, config)
    reasons.append(
        f"Weighted score {weighted_score:.2f} with T_go {config.thresholds.T_go:g}, "
        f"T_no {config.thresholds.T_no:g}, and floor {config.thresholds.floor:g}"
    )
    if confidence < config.confidence.min_confidence - 1e-12:
        missing.append(
            f"overall confidence {confidence:.2f} below {config.confidence.min_confidence:g}"
        )
        reasons.append("Overall confidence is below the minimum; the engine abstains")
        return _CoreResult(
            scores,
            weights,
            gates,
            None,
            confidence,
            weighted_score,
            VerdictLabel.INSUFFICIENT_EVIDENCE,
            weakest,
            None,
            None,
            missing,
            reasons,
        )

    reasons.append(f"Confidence {confidence:.4f} meets {config.confidence.min_confidence:g}")
    sensitivity = _sensitivity(scores, weights, verdict, config)
    stability = Stability.BORDERLINE if sensitivity.flipped else Stability.STABLE
    reasons.append(
        f"Sensitivity: {sensitivity.flipped} of {sensitivity.runs} runs flip the verdict "
        f"-> {stability.value}"
    )

    return _CoreResult(
        scores,
        weights,
        gates,
        None,
        confidence,
        weighted_score,
        verdict,
        weakest,
        stability,
        sensitivity,
        missing,
        reasons,
    )


def _to_verdict(request: VerdictRequest, config: VerdictConfig, core: _CoreResult) -> Verdict:
    suggestions: list[WhatWouldMakeGo] = []
    if core.score is not None and core.stability is not None:
        # Suggestions are computed separately to keep the core's sensitivity recursion pure.
        for dimension in DIMENSIONS:
            original_item = next(item for item in core.scores if item.dimension == dimension)
            if original_item.score is None:
                continue
            candidate = original_item.score
            first_go: WhatWouldMakeGo | None = None
            while candidate < 5:
                candidate = min(5.0, candidate + config.whatif.step)
                changed = request.model_copy(deep=True)
                changed.scores = [
                    item.model_copy(update={"score": candidate})
                    if item.dimension == dimension
                    else item
                    for item in changed.scores
                ]
                result = _core(changed, config)
                if result.verdict == VerdictLabel.GO:
                    assert result.score is not None
                    suggestion = WhatWouldMakeGo(
                        change=(
                            f"Raise {dimension.value.replace('_', ' ')} from "
                            f"{original_item.score:g} to {candidate:g}"
                        ),
                        dimension=dimension,
                        from_score=original_item.score,
                        to_score=candidate,
                        new_score=round(float(result.score), 2),
                        new_verdict=result.verdict,
                        new_stability=result.stability,
                    )
                    if first_go is None:
                        first_go = suggestion
                    if result.stability == Stability.STABLE:
                        first_go = suggestion
                        break
            if first_go is not None:
                suggestions.append(first_go)
        suggestions.sort(key=lambda item: _suggestion_sort_key(item, core.weights))
        suggestions = suggestions[: config.whatif.max_suggestions]

    reasons = list(core.reasons)
    if suggestions:
        reasons.append(f"Found {len(suggestions)} score change(s) that can reach GO")
    return Verdict(
        idea_id=request.idea_id,
        version=request.version,
        run_id=request.run_id,
        verdict=core.verdict,
        stability=core.stability,
        score=None if core.score is None else round(core.score, 2),
        confidence=core.confidence,
        gates=core.gates,
        deciding_gate=core.deciding_gate,
        weights=core.weights,
        thresholds=config.thresholds,
        scores=core.scores,
        weakest_dimension=core.weakest,
        what_would_make_go=suggestions,
        sensitivity=core.sensitivity,
        missing=core.missing,
        reasons=reasons,
        versions=VerdictVersions(
            engine=ENGINE_VERSION,
            rubrics=request.rubrics_version,
            profile_weights=("custom" if request.weights_override else request.profile.goal.value),
            config=config.version,
        ),
    )


def decide(request: VerdictRequest, config: VerdictConfig) -> Verdict:
    """Evaluate gates, challenge penalties, score, confidence and stability."""
    return _to_verdict(request, config, _core(request, config))


def whatif(request: WhatIfRequest, config: VerdictConfig) -> Verdict:
    """Apply score changes and run the same deterministic algorithm again."""
    changed = request.base.model_copy(deep=True)
    replacements = {change.dimension: change.new_score for change in request.changes}
    changed.scores = [
        item.model_copy(update={"score": replacements[item.dimension]})
        if item.dimension in replacements
        else item
        for item in changed.scores
    ]
    return decide(changed, config)
