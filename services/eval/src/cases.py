"""Verdict-tuning cases (guide section 10): real ideas with a student profile, run through the
system once, and a verdict a person gave without seeing the system's answer.

    eval/verdict/labelled_set.yaml   ideas, profiles and human labels (people edit this)
    eval/verdict/requests.jsonl      frozen VerdictRequest per case (M9's scores and gate facts),
                                     written by eval/verdict/run_cases.py run

Freezing M9's output means tuning (which only changes M11's thresholds) costs no model calls and
gives the same answer every time. These ideas are never used to train the scoring model
(eval/verdict/labelled_idea_ids.txt lists them for the M10t leakage check).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from idea_schemas import Compute, Goal, StudentProfile, VerdictLabel, VerdictRequest

LABELS = [v.value for v in VerdictLabel]
GO, NO_GO = VerdictLabel.GO.value, VerdictLabel.NO_GO.value

PROFILES: dict[str, StudentProfile] = {
    "portfolio_10h": StudentProfile(
        user_id="u_eval1",
        skills=["python", "react"],
        hours_per_week=10,
        weeks_available=12,
        team_size=2,
        compute=Compute.LAPTOP,
        goal=Goal.PORTFOLIO,
        interests=["education", "productivity"],
        profile_version=1,
    ),
    "startup_20h": StudentProfile(
        user_id="u_eval2",
        skills=["javascript", "node", "sql"],
        hours_per_week=20,
        weeks_available=10,
        team_size=3,
        compute=Compute.LAPTOP,
        goal=Goal.STARTUP,
        interests=["finance", "small business"],
        profile_version=1,
    ),
    "course_6h": StudentProfile(
        user_id="u_eval3",
        skills=["java", "android"],
        hours_per_week=6,
        weeks_available=8,
        team_size=1,
        compute=Compute.LAPTOP,
        goal=Goal.COURSE_PROJECT,
        interests=["health", "games"],
        profile_version=1,
    ),
}


def load(path: Path) -> list[dict[str, Any]]:
    """Cases from the YAML, each with its frozen ``request`` attached when it has been run."""
    cases = list(yaml.safe_load(path.read_text(encoding="utf-8")).get("cases") or [])
    frozen = path.parent / "requests.jsonl"
    if frozen.exists():
        by_id = {}
        for line in frozen.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                by_id[row["case_id"]] = row["request"]
        for c in cases:
            if c["id"] in by_id:
                c["request"] = by_id[c["id"]]
    return cases


def labelled(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cases a person labelled AND the system has run on."""
    return [c for c in cases if c.get("label") in LABELS and "request" in c]


def to_request(case: dict[str, Any]) -> VerdictRequest:
    if "request" not in case:
        raise ValueError(f"case {case['id']} has not been run yet (run_cases.py run)")
    return VerdictRequest.model_validate(case["request"])


def confusion(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """pairs = (human label, engine label). Rows are human labels, columns the engine's.

    ``go_on_nogo`` counts the worst error (guide 10.3): the engine said GO where a person said
    NO-GO. It is reported on its own, not only inside accuracy."""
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
    nogo = sum(matrix[NO_GO].values())
    return {
        "n": n,
        "accuracy": round(correct / n, 3) if n else None,
        "macro_f1": round(sum(f1s) / len(f1s), 3) if f1s else None,
        "go_on_nogo": matrix[NO_GO][GO],
        "go_on_nogo_rate": round(matrix[NO_GO][GO] / nogo, 3) if nogo else None,
        "matrix": matrix,
    }


def format_matrix(c: dict[str, Any]) -> str:
    short = {"GO": "GO", "PIVOT": "PIVOT", "NO-GO": "NO-GO", "INSUFFICIENT_EVIDENCE": "INSUF"}
    head = "human \\ engine " + "".join(f"{short[e]:>7}" for e in LABELS)
    rows = [f"{short[h]:<15}" + "".join(f"{c['matrix'][h][e]:>7}" for e in LABELS) for h in LABELS]
    tail = (
        f"n={c['n']} accuracy={c['accuracy']} macro-F1={c['macro_f1']} "
        f"GO-on-NO-GO={c['go_on_nogo']} (rate {c['go_on_nogo_rate']})"
    )
    return "\n".join([head, *rows, tail])
