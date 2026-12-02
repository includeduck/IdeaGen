"""Export AI drafts for a person to review and import that person's corrected labels."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from pathlib import Path

from idea_schemas.finetune import TrainingExample

from jobs.finetune.prepare_dataset import _target

FIELDS = [
    "idea_id",
    "dimension",
    "context",
    "sources_and_quotes",
    "draft_score",
    "draft_confidence",
    "draft_evidence_ids",
    "draft_reason",
    "reviewer",
    "checked",
    "final_score",
    "final_confidence",
    "final_evidence_ids",
    "final_reason",
]


def export_review(drafts: Path, manifest: Path, output: Path) -> int:
    examples = [
        TrainingExample.model_validate_json(line)
        for line in drafts.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    audit = [
        json.loads(line)
        for line in manifest.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    audit_by_key = {f"{row['idea_id']}/{row['dimension']}": row for row in audit}
    if len(audit_by_key) != len(audit) or len(examples) != len(audit):
        raise ValueError("draft and manifest rows must match one-to-one")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for example in examples:
            key = f"{example.idea_id}/{example.dimension.value}"
            row = audit_by_key.get(key)
            if row is None:
                raise ValueError(f"missing audit row for {key}")
            target = _target(example)
            writer.writerow(
                {
                    "idea_id": example.idea_id,
                    "dimension": example.dimension.value,
                    "context": example.messages[1].content,
                    "sources_and_quotes": json.dumps(row["evidence"], ensure_ascii=False),
                    "draft_score": target["score"],
                    "draft_confidence": target["confidence"],
                    "draft_evidence_ids": json.dumps(target["evidence_ids"]),
                    "draft_reason": target["reason"],
                    "reviewer": "",
                    "checked": "",
                    "final_score": "",
                    "final_confidence": "",
                    "final_evidence_ids": "",
                    "final_reason": "",
                }
            )
    return len(examples)


def _number(value: str, label: str, low: float, high: float) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise ValueError(f"{label} must be numeric") from exc
    if not math.isfinite(number) or not low <= number <= high:
        raise ValueError(f"{label} must be finite and in [{low}, {high}]")
    return number


def import_review(drafts: Path, review_csv: Path, output: Path) -> tuple[int, int]:
    examples = [
        TrainingExample.model_validate_json(line)
        for line in drafts.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_key = {f"{e.idea_id}/{e.dimension.value}": e for e in examples}
    if len(by_key) != len(examples):
        raise ValueError("draft input contains duplicate idea/dimension rows")
    reviewed: set[str] = set()
    with review_csv.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or not set(FIELDS) <= set(reader.fieldnames):
            raise ValueError(f"review CSV must contain fields: {FIELDS}")
        for line_number, row in enumerate(reader, 2):
            key = f"{row['idea_id']}/{row['dimension']}"
            if key in reviewed:
                raise ValueError(f"duplicate review row at line {line_number}: {key}")
            example = by_key.get(key)
            if example is None:
                raise ValueError(f"unknown review row at line {line_number}: {key}")
            reviewed.add(key)
            checked = row["checked"].strip().lower()
            if checked not in {"yes", "no", ""}:
                raise ValueError(f"line {line_number}: checked must be yes, no, or blank")
            if checked != "yes":
                continue
            reviewer = row["reviewer"].strip()
            if not reviewer or reviewer.startswith("AI:"):
                raise ValueError(f"line {line_number}: enter the human reviewer's attribution")
            score = _number(row["final_score"], "final_score", 0, 5)
            confidence = _number(row["final_confidence"], "final_confidence", 0, 1)
            evidence_ids = [
                value for value in re.split(r"[\s,;]+", row["final_evidence_ids"].strip()) if value
            ]
            if not evidence_ids:
                raise ValueError(f"line {line_number}: final_evidence_ids cannot be empty")
            if not row["final_reason"].strip():
                raise ValueError(f"line {line_number}: final_reason cannot be empty")
            target = {
                "score": score,
                "confidence": confidence,
                "evidence_ids": evidence_ids,
                "reason": row["final_reason"].strip(),
            }
            messages = list(example.messages)
            messages[2] = messages[2].model_copy(
                update={"content": json.dumps(target, ensure_ascii=False, separators=(",", ":"))}
            )
            updated = example.model_copy(
                update={"messages": messages, "hand_checked": True, "labelled_by": reviewer}
            )
            _target(updated)
            by_key[key] = updated
    # Preserve unreviewed draft rows and row order, while making human edits auditable in-place.
    result = [by_key[f"{e.idea_id}/{e.dimension.value}"] for e in examples]
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text("".join(e.model_dump_json() + "\n" for e in result), encoding="utf-8")
    temporary.replace(output)
    return len(reviewed), sum(e.hand_checked for e in result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    export_parser = sub.add_parser("export")
    export_parser.add_argument("drafts", type=Path)
    export_parser.add_argument("manifest", type=Path)
    export_parser.add_argument("output_csv", type=Path)
    import_parser = sub.add_parser("import")
    import_parser.add_argument("drafts", type=Path)
    import_parser.add_argument("review_csv", type=Path)
    import_parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "export":
        print(
            json.dumps(
                {"exported_rows": export_review(args.drafts, args.manifest, args.output_csv)}
            )
        )
    else:
        rows, checked = import_review(args.drafts, args.review_csv, args.output)
        print(json.dumps({"review_rows": rows, "human_checked_total": checked}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
