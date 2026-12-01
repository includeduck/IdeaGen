"""Contract tests: the rules the schemas enforce, and that generated files are current."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from idea_schemas import (
    Dimension,
    DimensionScore,
    EvidenceItem,
    Rubric,
    StudentProfile,
    TrainingExample,
    VerdictConfig,
    VerdictRequest,
    check_weights,
    load_verdict_config,
)
from idea_schemas import examples as ex
from idea_schemas.api.gateway import RunEvent
from idea_schemas.export import main as export_main
from idea_schemas.verdict import Thresholds

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- ids and evidence


@pytest.mark.parametrize("good", ["card_8f21#c2", "card_A1#c0"])
def test_evidence_id_accepts(good: str) -> None:
    item = ex.EVIDENCE[0].model_copy(update={"evidence_id": good})
    EvidenceItem.model_validate(item.model_dump())


@pytest.mark.parametrize("bad", ["card_8f21", "8f21#c2", "card_8f21#2", "card-8f21#c2"])
def test_evidence_id_rejects(bad: str) -> None:
    data = ex.EVIDENCE[0].model_dump()
    data["evidence_id"] = bad
    with pytest.raises(ValidationError):
        EvidenceItem.model_validate(data)


def test_unknown_fields_are_rejected() -> None:
    data = ex.PROFILE.model_dump()
    data["hours"] = 10  # typo of hours_per_week
    with pytest.raises(ValidationError):
        StudentProfile.model_validate(data)


# ---------------------------------------------------------------- scores


def _score(**over: Any) -> dict[str, Any]:
    base = ex.SCORES[0].model_dump()
    base.update(over)
    return base


def test_score_without_evidence_must_abstain() -> None:
    with pytest.raises(ValidationError, match="evidence id"):
        DimensionScore.model_validate(_score(evidence_ids=[]))


def test_abstained_score_shape() -> None:
    ok = _score(
        score=None,
        confidence=0.0,
        evidence_ids=[],
        abstained=True,
        abstain_reason="no competitor evidence in the KB",
    )
    DimensionScore.model_validate(ok)
    with pytest.raises(ValidationError):
        DimensionScore.model_validate({**ok, "score": 2.0})
    with pytest.raises(ValidationError):
        DimensionScore.model_validate({**ok, "abstain_reason": None})


@pytest.mark.parametrize("bad", [-0.1, 5.1])
def test_score_range(bad: float) -> None:
    with pytest.raises(ValidationError):
        DimensionScore.model_validate(_score(score=bad))


# ---------------------------------------------------------------- verdict request and config


def test_verdict_request_needs_all_six_dimensions_once() -> None:
    data = ex.VERDICT_REQUEST.model_dump()
    data["scores"][1] = copy.deepcopy(data["scores"][0])  # demand_pain twice, no competition
    with pytest.raises(ValidationError, match="exactly once"):
        VerdictRequest.model_validate(data)


def test_weights_must_sum_to_100() -> None:
    w = dict(ex.PORTFOLIO_WEIGHTS)
    check_weights(w)
    w[Dimension.LEARNING] = 25
    with pytest.raises(ValueError, match="add up to 100"):
        check_weights(w)


def test_thresholds_order() -> None:
    with pytest.raises(ValidationError):
        Thresholds(T_go=50, T_no=60)


def test_repo_verdict_config_is_valid_and_matches_brief() -> None:
    cfg = load_verdict_config(REPO / "config" / "verdict.yaml")
    assert isinstance(cfg, VerdictConfig)
    assert cfg.thresholds.T_go == 70 and cfg.thresholds.T_no == 50 and cfg.thresholds.floor == 1.5
    assert cfg.weights[ex.Goal.PORTFOLIO] == ex.PORTFOLIO_WEIGHTS


def test_available_hours() -> None:
    assert ex.PROFILE.available_hours == 10 * 12 * 2


# ---------------------------------------------------------------- the 5.4 worked example


def test_worked_example_score_is_70_5() -> None:
    """Sum of weight x score, scaled to 0-100 (divide by 5)."""
    by_dim = {s.dimension: s.score for s in ex.VERDICT_REQUEST.scores}
    total = sum(ex.PORTFOLIO_WEIGHTS[d] * (by_dim[d] or 0) for d in Dimension) / 5
    assert total == pytest.approx(70.5)
    assert ex.VERDICT.score == pytest.approx(70.5)


# ---------------------------------------------------------------- other formats


def test_rubric_needs_every_anchor_and_level() -> None:
    examples = [{"input": "x", "expected": {"score": i, "evidence_ids": []}} for i in range(6)]
    anchors = {i: f"level {i}" for i in range(6)}
    Rubric(dimension=Dimension.DEMAND_PAIN, version=1, anchors=anchors, examples=examples)
    with pytest.raises(ValidationError):
        Rubric(
            dimension=Dimension.DEMAND_PAIN,
            version=1,
            anchors={i: "x" for i in range(5)},
            examples=examples,
        )
    with pytest.raises(ValidationError):
        Rubric(dimension=Dimension.DEMAND_PAIN, version=1, anchors=anchors, examples=examples[:5])


def test_training_example_roles() -> None:
    line = {
        "messages": [
            {"role": "system", "content": "Score demand_pain using demand_pain@v1. JSON only."},
            {"role": "user", "content": "IDEA: ... EVIDENCE: [card_8f21#c2] ..."},
            {"role": "assistant", "content": '{"score": 3.5}'},
        ],
        "idea_id": "idea_5",
        "dimension": "demand_pain",
    }
    TrainingExample.model_validate(line)
    line["messages"] = list(reversed(line["messages"]))
    with pytest.raises(ValidationError):
        TrainingExample.model_validate(line)


# ---------------------------------------------------------------- generated files


def test_examples_round_trip() -> None:
    for name, value in ex.ALL.items():
        path = REPO / "schemas" / "examples" / f"{name}.json"
        data = json.loads(path.read_text("utf-8"))
        assert TypeAdapter(type(value)).validate_python(data) is not None, name
    events = json.loads((REPO / "schemas" / "examples" / "run_events.json").read_text("utf-8"))
    assert [RunEvent.model_validate(e).seq for e in events] == list(range(len(events)))


def test_generated_files_are_current() -> None:
    """If this fails: run `python -m idea_schemas.export` and commit the result."""
    assert export_main(["--check"]) == 0
