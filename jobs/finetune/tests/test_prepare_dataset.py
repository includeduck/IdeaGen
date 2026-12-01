import json

from idea_schemas import Dimension
from idea_schemas.finetune import ChatMessage, Role, TrainingExample

from jobs.finetune.prepare_dataset import split_by_idea, validate_coverage


def example(idea_id: str, dimension: Dimension, score: int) -> TrainingExample:
    return TrainingExample(
        idea_id=idea_id,
        dimension=dimension,
        hand_checked=False,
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


def test_sample_mode_validates_the_frozen_example_contract_without_acceptance_claims() -> None:
    validate_coverage([example("idea_1", Dimension.DEMAND_PAIN, 2)], require_acceptance=False)
