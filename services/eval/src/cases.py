"""Verdict-tuning cases (eval/verdict/labelled_set.yaml): a compact, human-readable form of a
VerdictRequest plus the label a human gave it, and the confusion-matrix arithmetic.

A case is labelled blind: the person reads the six scores, the evidence counts and the gate facts
and writes the verdict they would give. The engine's answer is never shown in the file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from idea_schemas import (
    Compute,
    Dimension,
    DimensionScore,
    GateInputs,
    Goal,
    StudentProfile,
    VerdictLabel,
    VerdictRequest,
)

LABELS = [v.value for v in VerdictLabel]


def load(path: Path) -> list[dict[str, Any]]:
    return list(yaml.safe_load(path.read_text(encoding="utf-8")).get("cases") or [])


def labelled(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [c for c in cases if c.get("label") in LABELS]


def to_request(case: dict[str, Any]) -> VerdictRequest:
    """Build the full VerdictRequest a case stands for."""
    hours = float(case.get("hours_available", 240))
    profile = StudentProfile(
        user_id="u_eval",
        skills=["python"],
        hours_per_week=hours / 12,
        weeks_available=12,
        team_size=1,
        compute=Compute.LAPTOP,
        goal=Goal(case.get("goal", "portfolio")),
        interests=[],
        profile_version=1,
    )
    scores = []
    for d in Dimension:
        raw = case["scores"].get(d.value)
        if raw is None:
            scores.append(
                DimensionScore(
                    dimension=d,
                    score=None,
                    confidence=0.0,
                    abstained=True,
                    abstain_reason="no evidence",
                    rubric_version="eval@v1",
                    model="eval",
                )
            )
        else:
            score, conf = raw
            scores.append(
                DimensionScore(
                    dimension=d,
                    score=float(score),
                    confidence=float(conf),
                    evidence_ids=["card_eval0000000000#c0"],
                    rubric_version="eval@v1",
                    model="eval",
                )
            )
    return VerdictRequest(
        idea_id="idea_eval",
        version=1,
        run_id=f"run_eval{case['id'].replace('-', '')}",
        profile=profile,
        scores=scores,
        gate_inputs=GateInputs(
            n_sources=int(case.get("sources", 3)),
            n_platforms=int(case.get("platforms", 2)),
            estimated_build_hours=float(case.get("build_hours", 100)),
            risk_blockers=list(case.get("blockers") or []),
            duplicate_of=case.get("duplicate_of"),
        ),
    )


def confusion(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """pairs = (human label, engine label). Rows are human labels, columns the engine's."""
    matrix = {h: {e: 0 for e in LABELS} for h in LABELS}
    for human, engine in pairs:
        matrix[human][engine] += 1
    n = len(pairs)
    correct = sum(matrix[x][x] for x in LABELS)
    f1s = []
    for x in LABELS:
        tp = matrix[x][x]
        fp = sum(matrix[h][x] for h in LABELS) - tp
        fn = sum(matrix[x].values()) - tp
        if tp + fp + fn:
            f1s.append(2 * tp / (2 * tp + fp + fn))
    return {
        "n": n,
        "accuracy": round(correct / n, 3) if n else None,
        "macro_f1": round(sum(f1s) / len(f1s), 3) if f1s else None,
        "matrix": matrix,
    }


def format_matrix(c: dict[str, Any]) -> str:
    short = {"GO": "GO", "PIVOT": "PIVOT", "NO-GO": "NO-GO", "INSUFFICIENT_EVIDENCE": "INSUF"}
    head = "human \\ engine " + "".join(f"{short[e]:>7}" for e in LABELS)
    rows = [f"{short[h]:<15}" + "".join(f"{c['matrix'][h][e]:>7}" for e in LABELS) for h in LABELS]
    return "\n".join([head, *rows, f"n={c['n']} accuracy={c['accuracy']} macro-F1={c['macro_f1']}"])
