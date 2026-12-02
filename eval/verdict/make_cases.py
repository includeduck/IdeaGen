"""Write unlabelled verdict cases for humans to label (brief M11: verdict tuning).

    python eval/verdict/make_cases.py --seed-cases 30           # spread across the verdict space
    python eval/verdict/make_cases.py --from-traces traces/     # real decisions from M13 traces
                                                                # (kubectl cp agentops:/traces ...)

New cases are appended to labelled_set.yaml with ``label: null``; existing cases and labels are
kept. Labelling is done by people, blind: read the scores and gate facts, write the verdict.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
SET = HERE / "labelled_set.yaml"
DIMS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
GOALS = ["startup", "portfolio", "course_project"]

HEADER = """\
# Verdict-tuning set (brief M11). Each case is one idea's scores and gate facts; a person writes
# the verdict they would give in `label` (GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE) and their
# name in `labelled_by`. Label blind: do not run the engine first.
#
# Fields: goal (weights), hours_available (student's total hours), scores (dimension: [score 0-5,
# confidence 0-1], or null = no evidence, abstained), sources / platforms (independent evidence),
# build_hours (estimate), blockers (legal/safety), duplicate_of (an existing product, same users).
#
# Used by: python eval/verdict/tune.py (confusion matrix, threshold search) and the nightly
# M13 harness (accuracy gate once >= 10 cases are labelled). Owner: wasay (v01-v15), rayyan
# (v16-v30). Cases from real runs come from make_cases.py --from-traces.
"""


def seed_case(i: int, rng: random.Random) -> dict[str, Any]:
    kind = rng.choices(
        ["normal", "thin", "slow", "blocked", "dup", "abstain"], [14, 3, 2, 1, 1, 2]
    )[0]
    centre = rng.uniform(1.2, 4.6)
    scores: dict[str, Any] = {}
    for d in DIMS:
        s = min(5.0, max(0.0, round((centre + rng.uniform(-1.3, 1.3)) * 2) / 2))
        scores[d] = [s, round(rng.uniform(0.45, 0.9), 2)]
    if kind == "abstain":
        scores[rng.choice(DIMS[:5])] = None
    hours = rng.choice([120, 180, 240, 360])
    case: dict[str, Any] = {
        "id": f"v{i:02d}",
        "goal": rng.choice(GOALS),
        "hours_available": hours,
        "scores": scores,
        "sources": rng.randint(3, 9),
        "platforms": rng.randint(2, 4),
        "build_hours": round(hours * rng.uniform(0.3, 0.95)),
        "blockers": [],
        "duplicate_of": None,
        "label": None,
        "labelled_by": None,
    }
    if kind == "thin":
        case["sources"], case["platforms"] = rng.randint(1, 3), 1
    elif kind == "slow":
        case["build_hours"] = round(hours * rng.uniform(1.1, 1.6))
    elif kind == "blocked":
        case["blockers"] = ["stores student health data without consent"]
    elif kind == "dup":
        case["duplicate_of"] = "an existing app with the same features for the same users"
        case["scores"]["differentiation"] = [1.5, 0.7]
    return case


def from_traces(folder: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted(folder.glob("run_*.jsonl")):
        for line in p.read_text("utf-8").splitlines():
            rec = json.loads(line)
            if rec.get("kind") != "decision" or rec.get("tool") != "verdict":
                continue
            req = json.loads(rec["input"])
            g = req["gate_inputs"]
            prof = req["profile"]
            out.append(
                {
                    "id": f"r_{p.stem[4:]}",
                    "goal": prof["goal"],
                    "hours_available": prof["hours_per_week"] * prof["weeks_available"],
                    "scores": {
                        s["dimension"]: None
                        if s.get("abstained")
                        else [s["score"], s["confidence"]]
                        for s in req["scores"]
                    },
                    "sources": g["n_sources"],
                    "platforms": g["n_platforms"],
                    "build_hours": g["estimated_build_hours"],
                    "blockers": g.get("risk_blockers") or [],
                    "duplicate_of": g.get("duplicate_of"),
                    "label": None,
                    "labelled_by": None,
                }
            )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed-cases", type=int, default=0)
    ap.add_argument("--from-traces", type=Path)
    args = ap.parse_args()
    data = yaml.safe_load(SET.read_text("utf-8")) if SET.exists() else None
    cases = list((data or {}).get("cases") or [])
    have = {c["id"] for c in cases}
    new: list[dict[str, Any]] = []
    if args.seed_cases:
        rng = random.Random(4032)
        new += [seed_case(i, rng) for i in range(1, args.seed_cases + 1)]
    if args.from_traces:
        new += from_traces(args.from_traces)
    added = [c for c in new if c["id"] not in have]
    body = yaml.safe_dump(
        {"version": 1, "cases": cases + added}, sort_keys=False, default_flow_style=None, width=100
    )
    SET.write_text(HEADER + body, encoding="utf-8")
    print(f"added {len(added)} cases; {len(cases) + len(added)} in {SET.name}")


if __name__ == "__main__":
    main()
