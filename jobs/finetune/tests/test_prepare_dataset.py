import json
from pathlib import Path

import pytest
from idea_schemas import Dimension
from idea_schemas.finetune import ChatMessage, Role, TrainingExample

from jobs.finetune.prepare_dataset import load_idea_ids, split_by_idea, validate_coverage


def example(
    idea_id: str,
    dimension: Dimension,
    score: int,
    *,
    hand_checked: bool = False,
) -> TrainingExample:
    return TrainingExample(
        idea_id=idea_id,
        dimension=dimension,
        hand_checked=hand_checked,
        messages=[
            ChatMessage(role=Role.SYSTEM, content=f"Score on {dimension.value}."),
            ChatMessage(role=Role.USER, content="IDEA: sample; EVIDENCE: card_A#c1"),
            ChatMessage(
                role=Role.ASSISTANT,
                content=json.dumps(
                    {
                        "score": score,
                        "confidence": 0.8,
                        "evidence_ids": ["card_A#c1"],
                        "reason": "fixture",
                    }
                ),
            ),
        ],
    )


def test_dataset_split_keeps_all_rows_for_an_idea_together() -> None:
    rows = [example(f"idea_{index}", Dimension.DEMAND_PAIN, index % 6) for index in range(10)]
    train, test = split_by_idea(rows)
    assert {row.idea_id for row in train}.isdisjoint({row.idea_id for row in test})
    assert len(train) + len(test) == len(rows)


def test_dataset_split_excludes_verdict_tuning_ideas_from_training_and_test() -> None:
    rows = [example(f"idea_{index}", Dimension.DEMAND_PAIN, index % 6) for index in range(10)]
    rows.append(example("idea_2", Dimension.RISK, 5))
    tuning_ids = {"idea_2", "idea_7"}

    train, test = split_by_idea(rows, excluded_idea_ids=tuning_ids)

    assert {row.idea_id for row in train}.isdisjoint({row.idea_id for row in test})
    assert ({row.idea_id for row in train} | {row.idea_id for row in test}).isdisjoint(tuning_ids)
    assert len(train) + len(test) == len(rows) - 3


def test_verdict_tuning_id_file_ignores_blank_and_comment_lines(tmp_path: Path) -> None:
    tuning_file = tmp_path / "tuning-ideas.txt"
    tuning_file.write_text("# section 10\nidea_5\n\nidea_8\n", encoding="utf-8")

    assert load_idea_ids(tuning_file) == {"idea_5", "idea_8"}


def test_sample_mode_validates_the_frozen_example_contract_without_acceptance_claims() -> None:
    validate_coverage([example("idea_1", Dimension.DEMAND_PAIN, 2)], require_acceptance=False)


def test_invalid_recorded_scorer_json_is_rejected() -> None:
    row = example("idea_1", Dimension.DEMAND_PAIN, 2)
    row.messages[2].content = (
        Path(__file__).parent / "fixtures" / "invalid_scorer_response.txt"
    ).read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="invalid assistant score JSON"):
        validate_coverage([row], require_acceptance=False)


def test_acceptance_validator_requires_and_accepts_counts_coverage_and_checked_labels() -> None:
    dimensions = list(Dimension)
    rows = [
        example(
            f"idea_{index}",
            dimensions[index % len(dimensions)],
            (index // len(dimensions)) % 6,
            hand_checked=index < 60,
        )
        for index in range(300)
    ]

    validate_coverage(rows, require_acceptance=True)
