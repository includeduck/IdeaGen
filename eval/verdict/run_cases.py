"""Build and run the verdict-tuning set (guide section 10): real ideas with profiles.

    python eval/verdict/run_cases.py select              # writes labelled_set.yaml (no labels)
                                                         # and labelled_idea_ids.txt
    # in the cluster (any pod with idea_schemas, e.g. orchestrator), with these files in /tmp:
    python /tmp/run_cases.py run /tmp/labelled_set.yaml /tmp/requests.jsonl
                                    # M9 /assess per idea -> frozen VerdictRequest

`select` takes KB-card ideas that are NOT in the M10t training capture (so tuning ideas never
train the model) plus a few hand-written edge cases, and spreads them over three profiles.
People then label labelled_set.yaml blind; `tune.py` and the nightly evaluation run M11 on the
frozen requests, so tuning costs no model calls.
"""

from __future__ import annotations

import argparse
import gzip
import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] if len(HERE.parents) > 1 else HERE  # repo root; in a pod, /tmp
PROFILE_KEYS = ["portfolio_10h", "startup_20h", "course_6h"]

HEADER = """\
# Verdict-tuning set (guide section 10): real ideas with a student profile. Label BLIND: read the
# idea and the profile, decide what you would tell this student, and write it in `label`
# (GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE) with your name in `labelled_by`. Do not run the
# system or open requests.jsonl first. Disagreements: both label, then settle and note it.
#
# Profiles (services/eval/src/cases.py PROFILES):
#   portfolio_10h  python+react, 10 h/week x 12 weeks, team of 2, goal portfolio
#   startup_20h    javascript+node+sql, 20 h/week x 10 weeks, team of 3, goal startup
#   course_6h      java+android, 6 h/week x 8 weeks, alone, goal course project
#
# Owner split: Wasay v01-v15, Rayyan v16-v30. Never used to train the scoring model
# (labelled_idea_ids.txt is the exclusion list for jobs/finetune/prepare_dataset.py).
"""

# Hand-written edge cases the KB sample would not reliably contain (guide 10.1: clear GOs, clear
# NO-GOs, borderline and thin-evidence cases).
EDGE_CASES = [
    (
        "Google Docs for students",
        "A browser word processor with real-time collaboration and comments, for students.",
        "portfolio_10h",
    ),
    (
        "Self-driving delivery robot",
        "Build and road-test an autonomous sidewalk delivery robot for campus food orders.",
        "course_6h",
    ),
    (
        "Bus timetable for one small town",
        "A web page that shows the next bus for the three routes in my home town.",
        "course_6h",
    ),
    (
        "Medical symptom checker for children",
        "Parents enter a child's symptoms and the app tells them which medicine and dose to give.",
        "startup_20h",
    ),
    (
        "Invoice reminders for freelancers",
        "Automatically chase late invoices for freelancers by email, with polite escalating "
        "reminders and a dashboard of who owes what.",
        "startup_20h",
    ),
    (
        "Lecture recordings to flashcards",
        "Turn my own lecture recordings into flashcards and short quizzes before exams.",
        "portfolio_10h",
    ),
]


def _capture_module() -> Any:
    path = ROOT / "services/validators/src/capture.py"
    spec = importlib.util.spec_from_file_location("capture_select", path)
    assert spec and spec.loader
    sys.path.insert(0, str(ROOT / "services/validators"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def select(n_cards: int = 24, training_ideas: int = 70) -> None:
    import yaml

    capture = _capture_module()
    with gzip.open(ROOT / "data/snapshot/cards.jsonl.gz", "rt", encoding="utf-8") as f:
        cards = [json.loads(line) for line in f if line.strip()]
    training = {c["id"] for c in capture.pick_cards(cards, training_ideas)}
    rest = [c for c in cards if c["id"] not in training]
    picked = capture.pick_cards(rest, n_cards)  # same rules (real-looking ideas), disjoint set
    assert not training & {c["id"] for c in picked}
    cases: list[dict[str, Any]] = []
    for i, c in enumerate(picked):
        text = capture.idea_text(c)
        title, _, body = text.partition("\n")
        cases.append(
            {
                "id": f"v{len(cases) + 1:02d}",
                "idea_id": "idea_" + c["id"].removeprefix("card_"),
                "source_card": c["id"],
                "title": title[:120],
                "text": (body or title)[:600],
                "profile": PROFILE_KEYS[i % 3],
                "label": None,
                "labelled_by": None,
            }
        )
    for title, text, profile in EDGE_CASES:
        n = len(cases) + 1
        cases.append(
            {
                "id": f"v{n:02d}",
                "idea_id": f"idea_edge{n:02d}",
                "source_card": None,
                "title": title,
                "text": text,
                "profile": profile,
                "label": None,
                "labelled_by": None,
            }
        )
    body = yaml.safe_dump(
        {"version": 2, "cases": cases}, sort_keys=False, width=100, allow_unicode=True
    )
    (HERE / "labelled_set.yaml").write_text(HEADER + body, encoding="utf-8")
    ids = "\n".join(c["idea_id"] for c in cases) + "\n"
    (HERE / "labelled_idea_ids.txt").write_text(ids, encoding="utf-8")
    print(
        f"{len(cases)} cases ({len(picked)} KB ideas, {len(EDGE_CASES)} edge cases); "
        f"none of the {len(training)} training-capture ideas"
    )


def run(cases_path: Path, out_path: Path, validators: str = "http://validators:8000") -> None:
    """In the cluster: M9 /assess for each case, then freeze the VerdictRequest M3 would send."""
    import httpx
    import yaml
    from idea_schemas import GateInputs, VerdictRequest

    sys.path.insert(0, str(ROOT / "services/eval"))
    sys.path.insert(0, "/tmp")
    try:
        from src.cases import PROFILES  # repo layout
    except ImportError:  # in a pod: cases.py copied to /tmp
        from cases import PROFILES  # type: ignore[no-redef]

    cases = yaml.safe_load(cases_path.read_text(encoding="utf-8"))["cases"]
    done = set()
    if out_path.exists():
        done = {json.loads(x)["case_id"] for x in out_path.read_text().splitlines() if x.strip()}
    with out_path.open("a", encoding="utf-8") as out:
        for c in cases:
            if c["id"] in done:
                continue
            profile = PROFILES[c["profile"]]
            t0 = time.monotonic()
            r = httpx.post(
                f"{validators}/assess",
                json={
                    "run_id": f"run_tune{c['id']}",
                    "title": c["title"],
                    "text": c["text"],
                    "profile": profile.model_dump(mode="json"),
                },
                timeout=600,
            )
            r.raise_for_status()
            a = r.json()
            req = VerdictRequest(
                idea_id=c["idea_id"],
                version=1,
                run_id=f"run_tune{c['id']}",
                profile=profile,
                scores=a["scores"],
                gate_inputs=GateInputs.model_validate(a["gate_inputs"]),
            )
            row = {"case_id": c["id"], "request": req.model_dump(mode="json")}
            out.write(json.dumps(row) + "\n")
            out.flush()
            abst = sum(s["abstained"] for s in a["scores"])
            print(
                f"{c['id']} {time.monotonic() - t0:5.1f}s abstained {abst}/6 calls {a['llm_calls']}"
            )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("select")
    r = sub.add_parser("run")
    r.add_argument("cases", type=Path)
    r.add_argument("out", type=Path)
    args = ap.parse_args()
    if args.cmd == "select":
        select()
    else:
        run(args.cases, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
