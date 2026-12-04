"""Synthetic unit fixtures only; these rows are not project labels or acceptance evidence."""

import json
from pathlib import Path

import pytest
from idea_schemas import Dimension
from idea_schemas.finetune import ChatMessage, Role, TrainingExample

from jobs.finetune.prepare_dataset import (
    load_idea_ids,
    partition_examples,
    split_by_idea,
    validate_coverage,
)


def example(
    idea_id: str,
    dimension: Dimension,
    score: int,
    *,
    hand_checked: bool = False,
) -> TrainingExample:
    evidence_id = "card_abc123#c0"
    return TrainingExample(
        idea_id=idea_id,
        dimension=dimension,
        hand_checked=hand_checked,
        labelled_by="synthetic-reviewer" if hand_checked else "AI:fixture",
        messages=[
            ChatMessage(role=Role.SYSTEM, content=f"Score on {dimension.value}."),
            ChatMessage(role=Role.USER, content=f"IDEA: sample; EVIDENCE: [{evidence_id}]"),
            ChatMessage(
                role=Role.ASSISTANT,
                content=json.dumps(
                    {
                        "score": score,
                        "confidence": 0.8,
                        "evidence_ids": [evidence_id],
                        "reason": "synthetic test fixture",
                    }
                ),
            ),
        ],
    )


def test_split_groups_ideas_and_is_reproducible() -> None:
    rows = [example(f"idea_{index}", Dimension.DEMAND_PAIN, index % 6) for index in range(10)]
    train, validation = split_by_idea(rows)
    train_again, validation_again = split_by_idea(rows)
    assert {row.idea_id for row in train}.isdisjoint({row.idea_id for row in validation})
    assert [row.idea_id for row in train] == [row.idea_id for row in train_again]
    assert [row.idea_id for row in validation] == [row.idea_id for row in validation_again]
    assert len(train) + len(validation) == len(rows)


def test_partition_prevents_checked_idea_leaking_into_train_or_validation() -> None:
    rows = [example(f"idea_{index}", Dimension.DEMAND_PAIN, index % 6) for index in range(12)]
    rows.extend(
        [
            example("idea_2", Dimension.COMPETITION, 3, hand_checked=True),
            example("idea_2", Dimension.RISK, 2),
        ]
    )
    partitions = partition_examples(rows, tuning_idea_ids=set())
    train_ids = {row.idea_id for row in partitions["train"]}
    validation_ids = {row.idea_id for row in partitions["validation"]}
    evaluation_ids = {row.idea_id for row in partitions["evaluation"]}
    assert evaluation_ids == {"idea_2"}
    assert "idea_2" not in train_ids | validation_ids
    assert train_ids.isdisjoint(validation_ids | evaluation_ids)


def test_partition_excludes_tuning_ids_from_every_split() -> None:
    rows = [example(f"idea_{index}", Dimension.DEMAND_PAIN, index % 6) for index in range(12)]
    rows.append(example("idea_2", Dimension.COMPETITION, 3, hand_checked=True))
    tuning = {"idea_2", "idea_7"}
    partitions = partition_examples(rows, tuning_idea_ids=tuning)
    all_ids = {row.idea_id for split in partitions.values() for row in split}
    assert all_ids.isdisjoint(tuning)
    assert all(row.idea_id != "idea_2" for split in partitions.values() for row in split)


def test_tuning_id_reader_ignores_blank_and_comment_lines(tmp_path: Path) -> None:
    tuning_file = tmp_path / "tuning-ideas.txt"
    tuning_file.write_text("# Section 10\nidea_abc123\n\nidea_8\n", encoding="utf-8")
    assert load_idea_ids(tuning_file) == {"idea_abc123", "idea_8"}


def test_sample_mode_accepts_one_schema_valid_row_without_acceptance_claim() -> None:
    report = validate_coverage(
        [example("idea_one", Dimension.DEMAND_PAIN, 2)], require_acceptance=False
    )
    assert report["examples"] == 1
    assert report["evidence_ids_checked_against_snapshot"] is False


def test_validator_rejects_invalid_json_and_citations_not_in_prompt() -> None:
    row = example("idea_one", Dimension.DEMAND_PAIN, 2)
    row.messages[2].content = (
        Path(__file__).parent / "fixtures" / "invalid_scorer_response.txt"
    ).read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="invalid assistant score JSON"):
        validate_coverage([row], require_acceptance=False)

    row.messages[2].content = json.dumps(
        {"score": 2, "confidence": 0.8, "evidence_ids": ["card_other#c0"], "reason": "no"}
    )
    with pytest.raises(ValueError, match="absent from its user message"):
        validate_coverage([row], require_acceptance=False)


def test_validator_requires_human_attribution_for_checked_labels() -> None:
    row = example("idea_one", Dimension.DEMAND_PAIN, 2, hand_checked=True).model_copy(
        update={"labelled_by": "AI:should-not-count"}
    )
    with pytest.raises(ValueError, match="no reviewer attribution"):
        validate_coverage([row], require_acceptance=False)


def test_positive_synthetic_acceptance_fixture_covers_dimensions_and_levels() -> None:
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
    evidence_ids = {"card_abc123#c0"}
    report = validate_coverage(
        rows,
        require_acceptance=True,
        allowed_evidence_ids=evidence_ids,
        allowed_idea_ids={f"idea_{index}" for index in range(300)},
    )
    assert report["examples"] == 300
    assert report["hand_checked_examples"] == 60


def test_acceptance_requires_real_snapshot_evidence_validation() -> None:
    rows = [example("idea_one", Dimension.DEMAND_PAIN, 2)]
    with pytest.raises(ValueError, match="at least 300"):
        validate_coverage(rows, require_acceptance=True)
