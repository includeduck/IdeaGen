from __future__ import annotations

import json
from pathlib import Path

import pytest
from idea_schemas import (
    AcceptedObjection,
    Dimension,
    Gate,
    GateStatus,
    Stability,
    VerdictLabel,
    WhatIfRequest,
    load_verdict_config,
)
from idea_schemas.examples import VERDICT_REQUEST

from services.verdict.src.engine import decide, whatif

ROOT = Path(__file__).resolve().parents[3]
CONFIG = load_verdict_config(ROOT / "config" / "verdict.yaml")


def request_with(**updates):
    return VERDICT_REQUEST.model_copy(update=updates, deep=True)


def with_score(request, dimension: Dimension, score: float):
    result = request.model_copy(deep=True)
    result.scores = [
        item.model_copy(update={"score": score}) if item.dimension == dimension else item
        for item in result.scores
    ]
    return result


def test_brief_example_reproduces_score_confidence_and_flips() -> None:
    result = decide(VERDICT_REQUEST, CONFIG)

    assert result.score == 70.5
    assert result.verdict == VerdictLabel.GO
    assert result.confidence == 0.6875
    assert result.stability == Stability.BORDERLINE
    assert result.sensitivity is not None
    assert result.sensitivity.runs == 14
    assert result.sensitivity.flipped == 4
    assert [item.description for item in result.sensitivity.flips] == [
        "competition weight 15 -> 18",
        "feasibility weight 25 -> 20",
        "learning weight 20 -> 16",
        "competition score 2 -> 1 (least confident)",
    ]
    assert result.what_would_make_go[0].dimension == Dimension.COMPETITION
    assert result.what_would_make_go[0].to_score == 3.0
    assert result.what_would_make_go[0].new_score == 73.5
    assert result.what_would_make_go[0].new_stability == Stability.STABLE


@pytest.mark.parametrize(
    ("sources", "platforms", "hours", "blockers", "duplicate", "expected"),
    [
        # one source fewer than the config requires (v1: 2 of 3; v2: 0 of 1)
        (CONFIG.gates.min_sources - 1, CONFIG.gates.min_platforms, 160, [], None, Gate.EVIDENCE),
        (3, 3, 241, [], None, Gate.FEASIBILITY),
        (3, 3, 160, ["privacy approval"], None, Gate.RISK),
        (3, 3, 160, [], "CloneCo", Gate.DUPLICATE),
    ],
)
def test_first_failed_gate_decides(
    sources, platforms, hours, blockers, duplicate, expected
) -> None:
    request = VERDICT_REQUEST.model_copy(deep=True)
    request.gate_inputs = request.gate_inputs.model_copy(
        update={
            "n_sources": sources,
            "n_platforms": platforms,
            "estimated_build_hours": hours,
            "risk_blockers": blockers,
            "duplicate_of": duplicate,
        }
    )
    if expected == Gate.DUPLICATE:
        request.scores = [
            item.model_copy(update={"score": 2.99})
            if item.dimension == Dimension.DIFFERENTIATION
            else item
            for item in request.scores
        ]

    result = decide(request, CONFIG)

    assert result.deciding_gate == expected
    assert result.gates[expected].status == GateStatus.FAIL
    assert result.score is None
    assert result.stability is None
    assert result.sensitivity is None


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (3.5, VerdictLabel.GO),
        (3.4995, VerdictLabel.PIVOT),
        (2.5, VerdictLabel.PIVOT),
        (2.4995, VerdictLabel.NO_GO),
    ],
)
def test_threshold_edges_use_full_precision(score, expected) -> None:
    request = VERDICT_REQUEST.model_copy(deep=True)
    request.scores = [item.model_copy(update={"score": score}) for item in request.scores]
    result = decide(request, CONFIG)
    assert result.verdict == expected


@pytest.mark.parametrize(
    ("score", "expected"), [(1.5, VerdictLabel.PIVOT), (1.49, VerdictLabel.PIVOT)]
)
def test_floor_boundary(score, expected) -> None:
    result = decide(with_score(VERDICT_REQUEST, Dimension.RISK, score), CONFIG)
    assert result.verdict == expected
    if score < CONFIG.thresholds.floor:
        assert result.weakest_dimension == Dimension.RISK


def test_evidence_gate_passes_exactly_at_the_configured_minimum() -> None:
    request = VERDICT_REQUEST.model_copy(deep=True)
    g = CONFIG.gates
    request.gate_inputs = request.gate_inputs.model_copy(
        update={"n_sources": g.min_sources, "n_platforms": g.min_platforms}
    )
    assert decide(request, CONFIG).gates[Gate.EVIDENCE].status == GateStatus.PASS
    request.gate_inputs = request.gate_inputs.model_copy(update={"n_sources": g.min_sources - 1})
    assert decide(request, CONFIG).gates[Gate.EVIDENCE].status == GateStatus.FAIL


def test_confidence_at_minimum_passes_and_below_abstains() -> None:
    at_minimum = VERDICT_REQUEST.model_copy(deep=True)
    at_minimum.scores = [
        item.model_copy(update={"confidence": 16 / 35}) for item in at_minimum.scores
    ]
    assert decide(at_minimum, CONFIG).confidence == pytest.approx(0.5)
    assert decide(at_minimum, CONFIG).verdict != VerdictLabel.INSUFFICIENT_EVIDENCE

    below = at_minimum.model_copy(deep=True)
    below.scores = [item.model_copy(update={"confidence": 0.27}) for item in below.scores]
    result = decide(below, CONFIG)
    assert result.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
    assert result.score is not None
    assert result.stability is None
    assert result.sensitivity is None


def test_abstained_dimension_is_reported_without_guessing() -> None:
    request = VERDICT_REQUEST.model_copy(deep=True)
    request.scores = [
        item.model_copy(
            update={
                "score": None,
                "confidence": 0.0,
                "abstained": True,
                "abstain_reason": "no evidence",
            }
        )
        if item.dimension == Dimension.LEARNING
        else item
        for item in request.scores
    ]
    result = decide(request, CONFIG)
    assert result.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
    assert result.score is None
    assert result.missing == ["learning: no evidence"]


def test_challenge_penalty_caps_after_three_accepted_objections() -> None:
    request = VERDICT_REQUEST.model_copy(deep=True)
    request.accepted_objections = [
        AcceptedObjection(
            dimension=Dimension.COMPETITION,
            claim=f"claim {n}",
            evidence_ids=["card_8f21#c2"],
        )
        for n in range(3)
    ]
    result = decide(request, CONFIG)
    competition = next(item for item in result.scores if item.dimension == Dimension.COMPETITION)
    assert competition.score == 1.0
    assert competition.confidence == pytest.approx(0.3)


def test_ties_for_weakest_dimension_prefer_higher_weight_then_enum_order() -> None:
    request = VERDICT_REQUEST.model_copy(deep=True)
    request.scores = [item.model_copy(update={"score": 2}) for item in request.scores]
    result = decide(request, CONFIG)
    assert result.weakest_dimension == Dimension.FEASIBILITY


def test_whatif_uses_the_same_complete_engine() -> None:
    result = whatif(
        WhatIfRequest(
            base=VERDICT_REQUEST,
            changes=[{"dimension": "competition", "new_score": 3.0}],
        ),
        CONFIG,
    )
    assert result.score == 73.5
    assert result.verdict == VerdictLabel.GO
    assert result.stability == Stability.STABLE


def test_output_is_deterministic() -> None:
    first = decide(VERDICT_REQUEST, CONFIG).model_dump_json()
    second = decide(VERDICT_REQUEST, CONFIG).model_dump_json()
    assert first == second
    json.loads(first)
