"""Validate M10t labelled examples and create idea-disjoint 80/20 splits.

Input is one frozen ``idea_schemas.TrainingExample`` JSON object per line. The script
does not call a hosted model or claim dataset acceptance; labels must already exist.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from idea_schemas.finetune import TrainingExample

DIMENSIONS = ("demand_pain", "competition", "differentiation", "feasibility", "risk", "learning")


def load_examples(path: Path) -> list[TrainingExample]:
    examples: list[TrainingExample] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            examples.append(TrainingExample.model_validate_json(line))
        except Exception as exc:
            raise ValueError(f"line {line_number}: {exc}") from exc
    if not examples:
        raise ValueError("input contains no labelled examples")
    return examples


def validate_coverage(examples: list[TrainingExample], *, require_acceptance: bool) -> None:
    if require_acceptance and len(examples) < 300:
        raise ValueError(f"acceptance requires at least 300 examples; found {len(examples)}")
    missing_dimensions = set(DIMENSIONS) - {example.dimension.value for example in examples}
    if require_acceptance and missing_dimensions:
        raise ValueError(f"missing dimensions: {', '.join(sorted(missing_dimensions))}")
    human_checked = sum(example.hand_checked for example in examples)
    if require_acceptance and human_checked < 60:
        raise ValueError(f"acceptance requires 60 human-checked examples; found {human_checked}")
    score_counts: Counter[int] = Counter()
    dimension_score_counts: Counter[tuple[str, int]] = Counter()
    for example in examples:
        try:
            target = json.loads(example.messages[2].content)
            score = target["score"]
            confidence = target["confidence"]
            evidence_ids = target["evidence_ids"]
            reason = target["reason"]
            if (
                isinstance(score, bool)
                or not isinstance(score, (int, float))
                or not 0 <= score <= 5
                or isinstance(confidence, bool)
                or not isinstance(confidence, (int, float))
                or not 0 <= confidence <= 1
                or not isinstance(evidence_ids, list)
                or not evidence_ids
                or not all(isinstance(item, str) and item for item in evidence_ids)
                or not isinstance(reason, str)
                or not reason.strip()
            ):
                raise ValueError
            if float(score).is_integer():
                score_counts[int(score)] += 1
                dimension_score_counts[(example.dimension.value, int(score))] += 1
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError(
                f"{example.idea_id}/{example.dimension.value}: invalid assistant score JSON"
            ) from exc
    if require_acceptance and set(score_counts) != set(range(6)):
        raise ValueError(f"acceptance requires score levels 0-5; found {sorted(score_counts)}")
    if require_acceptance:
        missing_pairs = [
            f"{dimension}/{score}"
            for dimension in DIMENSIONS
            for score in range(6)
            if not dimension_score_counts[(dimension, score)]
        ]
        if missing_pairs:
            raise ValueError(
                f"acceptance requires every dimension at score levels 0-5; missing {missing_pairs}"
            )


def split_by_idea(
    examples: list[TrainingExample], seed: int = 17
) -> tuple[list[TrainingExample], list[TrainingExample]]:
    idea_ids = sorted({example.idea_id for example in examples})
    random.Random(seed).shuffle(idea_ids)
    cut = (
        max(1, min(len(idea_ids) - 1, round(len(idea_ids) * 0.8)))
        if len(idea_ids) > 1
        else len(idea_ids)
    )
    train_ideas, test_ideas = set(idea_ids[:cut]), set(idea_ids[cut:])
    return (
        [example for example in examples if example.idea_id in train_ideas],
        [example for example in examples if example.idea_id in test_ideas],
    )


def write_jsonl(path: Path, examples: list[TrainingExample], *, trainer_format: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as output:
        for example in examples:
            value = (
                example.model_dump(
                    mode="json", exclude={"idea_id", "dimension", "hand_checked", "labelled_by"}
                )
                if trainer_format
                else example.model_dump(mode="json")
            )
            output.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("data/finetune/prepared"))
    parser.add_argument(
        "--require-acceptance",
        action="store_true",
        help="enforce >=300, all dimensions/scores, and >=60 human checked",
    )
    args = parser.parse_args()
    examples = load_examples(args.input)
    validate_coverage(examples, require_acceptance=args.require_acceptance)
    human_checked = [example for example in examples if example.hand_checked]
    unreviewed = [example for example in examples if not example.hand_checked]
    train, test = (
        split_by_idea(unreviewed)
        if len({row.idea_id for row in unreviewed}) > 1
        else (unreviewed, [])
    )
    write_jsonl(args.output_dir / "train.jsonl", train, trainer_format=True)
    write_jsonl(args.output_dir / "test.jsonl", test, trainer_format=True)
    write_jsonl(
        args.output_dir / "evaluation_human_checked.jsonl", human_checked, trainer_format=True
    )
    manifest = {
        "input_examples": len(examples),
        "distinct_ideas": len({example.idea_id for example in examples}),
        "train_examples": len(train),
        "test_examples": len(test),
        "human_checked_examples": len(human_checked),
        "by_dimension": dict(Counter(example.dimension.value for example in examples)),
        "by_score": dict(
            Counter(json.loads(example.messages[2].content)["score"] for example in examples)
        ),
        "train_test_idea_overlap": sorted(
            {example.idea_id for example in train} & {example.idea_id for example in test}
        ),
        "split_seed": 17,
        "split_basis": "idea_id; hand_checked rows excluded from train/test",
    }
    (args.output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
