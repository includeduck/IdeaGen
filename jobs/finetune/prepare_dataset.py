"""Validate M10t labels and create idea-disjoint train/validation/evaluation splits."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import random
import re
from collections import Counter
from pathlib import Path
from typing import Any

from idea_schemas.finetune import TrainingExample

DIMENSIONS = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
_EVIDENCE_ID = re.compile(r"card_[A-Za-z0-9]+#c\d+")
_INTEGER_SCORE = set(range(6))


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


def load_idea_ids(path: Path) -> set[str]:
    """Read the separately maintained Section 10 idea IDs, one per line."""
    values = {
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    malformed = sorted(value for value in values if not re.fullmatch(r"idea_[A-Za-z0-9]+", value))
    if malformed:
        raise ValueError(f"malformed idea IDs in {path}: {malformed[:5]}")
    return values


def _target(example: TrainingExample) -> dict[str, Any]:
    try:
        value = json.loads(example.messages[2].content)
    except json.JSONDecodeError as exc:
        raise ValueError("invalid assistant score JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("assistant target must be a JSON object")
    required = {"score", "confidence", "evidence_ids", "reason"}
    if not required <= value.keys():
        raise ValueError(f"assistant target missing fields: {sorted(required - value.keys())}")
    score = value["score"]
    confidence = value["confidence"]
    evidence_ids = value["evidence_ids"]
    reason = value["reason"]
    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or not math.isfinite(score)
        or not 0 <= score <= 5
    ):
        raise ValueError("score must be finite and in [0, 5]")
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not math.isfinite(confidence)
        or not 0 <= confidence <= 1
    ):
        raise ValueError("confidence must be finite and in [0, 1]")
    if (
        not isinstance(evidence_ids, list)
        or not evidence_ids
        or not all(isinstance(item, str) and _EVIDENCE_ID.fullmatch(item) for item in evidence_ids)
        or len(evidence_ids) != len(set(evidence_ids))
    ):
        raise ValueError("evidence_ids must be unique, valid, nonempty evidence IDs")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("reason must be a nonempty string")
    supplied = set(_EVIDENCE_ID.findall(example.messages[1].content))
    if not set(evidence_ids) <= supplied:
        raise ValueError("assistant target cites evidence IDs absent from its user message")
    return value


def validate_coverage(
    examples: list[TrainingExample],
    *,
    require_acceptance: bool,
    allowed_evidence_ids: set[str] | None = None,
    allowed_idea_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Validate each example and return auditable counts; acceptance is fail-closed."""
    if not examples:
        raise ValueError("dataset contains no examples")
    dimensions_seen: set[str] = set()
    score_counts: Counter[str] = Counter()
    dimension_score_counts: Counter[tuple[str, int]] = Counter()
    checked_count = 0
    keys: set[tuple[str, str]] = set()
    rows_by_idea: Counter[str] = Counter()
    for example in examples:
        key = (example.idea_id, example.dimension.value)
        if key in keys:
            raise ValueError(f"duplicate idea/dimension example: {key[0]}/{key[1]}")
        keys.add(key)
        rows_by_idea[example.idea_id] += 1
        dimensions_seen.add(example.dimension.value)
        if example.hand_checked:
            checked_count += 1
            if (
                not example.labelled_by
                or not example.labelled_by.strip()
                or example.labelled_by.startswith("AI:")
            ):
                raise ValueError(
                    f"{key[0]}/{key[1]} is hand-checked but has no reviewer attribution"
                )
        target = _target(example)
        if allowed_evidence_ids is not None:
            unknown = sorted(set(target["evidence_ids"]) - allowed_evidence_ids)
            if unknown:
                raise ValueError(f"{key[0]}/{key[1]} cites absent snapshot evidence: {unknown[:5]}")
        if allowed_idea_ids is not None and key[0] not in allowed_idea_ids:
            raise ValueError(f"idea ID is absent from snapshot card mapping: {key[0]}")
        score = target["score"]
        score_counts[str(score)] += 1
        if float(score).is_integer():
            dimension_score_counts[(key[1], int(score))] += 1

    report: dict[str, Any] = {
        "examples": len(examples),
        "distinct_ideas": len(rows_by_idea),
        "hand_checked_examples": checked_count,
        "by_dimension": dict(sorted(Counter(e.dimension.value for e in examples).items())),
        "by_score": dict(sorted(score_counts.items())),
        "by_dimension_score": {
            f"{dimension}/{score}": dimension_score_counts[(dimension, score)]
            for dimension in DIMENSIONS
            for score in sorted(_INTEGER_SCORE)
            if dimension_score_counts[(dimension, score)]
        },
        "evidence_ids_checked_against_snapshot": allowed_evidence_ids is not None,
        "idea_ids_checked_against_snapshot": allowed_idea_ids is not None,
    }
    if require_acceptance:
        if len(examples) < 300:
            raise ValueError(
                f"acceptance requires at least 300 eligible examples; found {len(examples)}"
            )
        missing_dimensions = sorted(set(DIMENSIONS) - dimensions_seen)
        if missing_dimensions:
            raise ValueError(f"acceptance missing dimensions: {missing_dimensions}")
        if checked_count < 60:
            raise ValueError(
                f"acceptance requires at least 60 human-checked examples; found {checked_count}"
            )
        missing_pairs = [
            f"{dimension}/{score}"
            for dimension in DIMENSIONS
            for score in sorted(_INTEGER_SCORE)
            if dimension_score_counts[(dimension, score)] == 0
        ]
        if missing_pairs:
            raise ValueError(f"acceptance missing dimension/score coverage: {missing_pairs}")
        if allowed_evidence_ids is None:
            raise ValueError("acceptance requires evidence IDs checked against the KB snapshot")
        if allowed_idea_ids is None:
            raise ValueError("acceptance requires idea IDs checked against the KB snapshot")
        if any(
            not e.hand_checked and not (e.labelled_by or "").startswith("AI:") for e in examples
        ):
            raise ValueError("unchecked labels must retain AI:<model> attribution")
    return report


def split_by_idea(
    examples: list[TrainingExample],
    seed: int = 17,
    excluded_idea_ids: set[str] | None = None,
) -> tuple[list[TrainingExample], list[TrainingExample]]:
    """Deterministic 80/20 split. All rows for an idea remain in the same partition."""
    excluded = excluded_idea_ids or set()
    eligible = [example for example in examples if example.idea_id not in excluded]
    idea_ids = sorted({example.idea_id for example in eligible})
    if len(idea_ids) < 2:
        raise ValueError("at least two eligible idea IDs are required for a train/validation split")
    random.Random(seed).shuffle(idea_ids)
    cut = max(1, min(len(idea_ids) - 1, round(len(idea_ids) * 0.8)))
    train_ideas, validation_ideas = set(idea_ids[:cut]), set(idea_ids[cut:])
    return (
        [example for example in eligible if example.idea_id in train_ideas],
        [example for example in eligible if example.idea_id in validation_ideas],
    )


def partition_examples(
    examples: list[TrainingExample],
    *,
    tuning_idea_ids: set[str],
    seed: int = 17,
) -> dict[str, list[TrainingExample]]:
    """Hold reviewed ideas for evaluation and exclude tuning ideas from every partition."""
    eligible = [example for example in examples if example.idea_id not in tuning_idea_ids]
    evaluation = [example for example in eligible if example.hand_checked]
    evaluation_ideas = {example.idea_id for example in evaluation}
    unchecked_trainval = [
        example
        for example in eligible
        if not example.hand_checked and example.idea_id not in evaluation_ideas
    ]
    train, validation = split_by_idea(unchecked_trainval, seed=seed)
    sets = {
        "train": {example.idea_id for example in train},
        "validation": {example.idea_id for example in validation},
        "evaluation": evaluation_ideas,
    }
    if (
        sets["train"] & sets["validation"]
        or sets["train"] & sets["evaluation"]
        or sets["validation"] & sets["evaluation"]
    ):
        raise RuntimeError("train/validation/evaluation idea leakage detected")
    if any(sets[name] & tuning_idea_ids for name in sets):
        raise RuntimeError("verdict-tuning idea leakage detected")
    return {"train": train, "validation": validation, "evaluation": evaluation}


def read_snapshot_evidence(path: Path) -> tuple[set[str], str, int]:
    """Read exported KB evidence IDs and return IDs, compressed-file SHA-256, row count."""
    if not path.is_file():
        raise FileNotFoundError(f"KB evidence snapshot not found: {path}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    opener = gzip.open if path.suffix == ".gz" else open
    ids: set[str] = set()
    count = 0
    with opener(path, "rt", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
                evidence_id = item["evidence_id"]
                card_id = item["card_id"]
                quote = item["quote"]
                if not isinstance(quote, str) or not quote.strip():
                    raise ValueError("empty quote")
                if not _EVIDENCE_ID.fullmatch(evidence_id) or not evidence_id.startswith(
                    card_id + "#c"
                ):
                    raise ValueError("evidence/card ID mismatch")
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"invalid evidence snapshot row {line_number}: {exc}") from exc
            if evidence_id in ids:
                raise ValueError(f"duplicate evidence ID in snapshot: {evidence_id}")
            ids.add(evidence_id)
            count += 1
    return ids, digest, count


def read_snapshot_card_metadata(path: Path) -> tuple[str, int, int, set[str]]:
    """Return compressed hash, row/unique counts, and canonical idea IDs."""
    if not path.is_file():
        raise FileNotFoundError(f"KB card snapshot not found: {path}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    opener = gzip.open if path.suffix == ".gz" else open
    card_ids: set[str] = set()
    rows = 0
    with opener(path, "rt", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                card_id = json.loads(line)["id"]
                if not isinstance(card_id, str) or not re.fullmatch(r"card_[A-Za-z0-9]+", card_id):
                    raise ValueError("invalid card id")
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"invalid card snapshot row {line_number}: {exc}") from exc
            rows += 1
            card_ids.add(card_id)
    idea_ids = {"idea_" + card_id.removeprefix("card_") for card_id in card_ids}
    return digest, rows, len(card_ids), idea_ids


def write_jsonl(path: Path, examples: list[TrainingExample], *, trainer_format: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as output:
        for example in examples:
            value = (
                example.model_dump(
                    mode="json", exclude={"idea_id", "dimension", "hand_checked", "labelled_by"}
                )
                if trainer_format
                else example.model_dump(mode="json")
            )
            output.write(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("data/finetune/prepared"))
    parser.add_argument("--snapshot-cards", type=Path, default=Path("data/snapshot/cards.jsonl.gz"))
    parser.add_argument(
        "--snapshot-chunks", type=Path, default=Path("data/snapshot/kb_chunks.jsonl.gz")
    )
    parser.add_argument("--verdict-tuning-ideas", type=Path)
    parser.add_argument("--require-acceptance", action="store_true")
    parser.add_argument("--seed", type=int, default=17)
    args = parser.parse_args()
    if args.require_acceptance and args.verdict_tuning_ideas is None:
        parser.error("--require-acceptance requires --verdict-tuning-ideas")
    examples = load_examples(args.input)
    tuning_ids = load_idea_ids(args.verdict_tuning_ideas) if args.verdict_tuning_ideas else set()
    if args.require_acceptance and not tuning_ids:
        raise ValueError("acceptance requires a nonempty Section 10 verdict-tuning ID file")
    eligible = [example for example in examples if example.idea_id not in tuning_ids]
    evidence_ids, snapshot_hash, evidence_count = read_snapshot_evidence(args.snapshot_chunks)
    cards_hash, card_rows, distinct_cards, idea_ids = read_snapshot_card_metadata(
        args.snapshot_cards
    )
    coverage = validate_coverage(
        eligible,
        require_acceptance=args.require_acceptance,
        allowed_evidence_ids=evidence_ids,
        allowed_idea_ids=idea_ids,
    )
    partitions = partition_examples(eligible, tuning_idea_ids=tuning_ids, seed=args.seed)
    output_dir: Path = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in partitions.items():
        write_jsonl(output_dir / f"{name}.jsonl", rows, trainer_format=True)
    manifest = {
        "source_file": str(args.input),
        "source_sha256": hashlib.sha256(args.input.read_bytes()).hexdigest(),
        "snapshot_chunks_file": str(args.snapshot_chunks),
        "snapshot_chunks_sha256": snapshot_hash,
        "snapshot_evidence_rows": evidence_count,
        "snapshot_cards_file": str(args.snapshot_cards),
        "snapshot_cards_sha256": cards_hash,
        "snapshot_card_rows": card_rows,
        "snapshot_distinct_cards": distinct_cards,
        "coverage": coverage,
        "tuning_idea_count": len(tuning_ids),
        "tuning_idea_ids": sorted(tuning_ids),
        "counts": {name: len(rows) for name, rows in partitions.items()},
        "ideas": {
            name: sorted({example.idea_id for example in rows}) for name, rows in partitions.items()
        },
        "overlap": {
            "train_validation": sorted(
                {e.idea_id for e in partitions["train"]}
                & {e.idea_id for e in partitions["validation"]}
            ),
            "train_evaluation": sorted(
                {e.idea_id for e in partitions["train"]}
                & {e.idea_id for e in partitions["evaluation"]}
            ),
            "validation_evaluation": sorted(
                {e.idea_id for e in partitions["validation"]}
                & {e.idea_id for e in partitions["evaluation"]}
            ),
            "tuning": sorted(
                set().union(
                    *(
                        set(value)
                        for value in {
                            name: {e.idea_id for e in rows} for name, rows in partitions.items()
                        }.values()
                    )
                )
                & tuning_ids
            ),
        },
        "split_seed": args.seed,
        "split_basis": "idea_id; checked ideas held out for evaluation; Section 10 ideas excluded",
        "acceptance_requested": args.require_acceptance,
        "accepted": args.require_acceptance,
    }
    manifest_path = output_dir / "manifest.json"
    temporary = manifest_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    temporary.replace(manifest_path)
    print(
        json.dumps(
            {
                "counts": manifest["counts"],
                "overlap": manifest["overlap"],
                "accepted": manifest["accepted"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
