"""Capture production-shaped M10 ScoreRequests for the M10t dataset (issue #15).

Runs M9's own scorer functions (demand, market, fit, risk: the same KB searches, features and
prompt text as a live Validate) on ideas taken from KB cards, and records every ScoreRequest at the
point it would be sent to M10, instead of sending it. Output is Rayyan's drafter envelope, one per
line: {"idea_id", "idea_card_id", "request"}.

Two deliberate differences from a live run, so the data is useful and cheap:
- the idea's own card is removed from its evidence (otherwise every idea "finds itself" in the KB);
- the duplicate and risk-blocker model calls are skipped: they only feed the M11 gates, not any
  ScoreRequest. The feasibility estimator still runs, because feasibility and learning features
  depend on it (one model call per idea, through M5).

Profiles: three fixed, documented student profiles (CAPTURE_PROFILES), assigned in turn.

    kubectl -n idea-validator cp data/snapshot/cards.jsonl.gz <validators-pod>:/tmp/cards.jsonl.gz
    kubectl -n idea-validator cp services/validators/src/capture.py <validators-pod>:/tmp/capture.py
    kubectl -n idea-validator exec <validators-pod> -- sh -c \\
      'cd /app && python /tmp/capture.py /tmp/cards.jsonl.gz /tmp/m9_candidates.jsonl --ideas 70'
    kubectl -n idea-validator cp <validators-pod>:/tmp/m9_candidates.jsonl \\
      data/finetune/m9_candidates.jsonl
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import random
import re
import sys
import threading
from pathlib import Path
from typing import Any

import httpx
from idea_schemas import Compute, Dimension, DimensionScore, EvidenceItem, Goal, StudentProfile
from idea_schemas.api.internal import ScoreRequest

try:  # run from the service dir (repo: services/validators; image: /app) the package is "src"
    from src import assess
except ImportError:  # pragma: no cover  (run as /tmp/capture.py with cwd /app)
    sys.path[:0] = [os.getcwd(), str(Path(__file__).resolve().parents[1])]
    from src import assess

SKIPPED_CALLS = {"duplicate_check", "risk_blockers"}  # gate facts only, not ScoreRequest inputs
CAPTURE_PROFILES = [
    StudentProfile(
        user_id="u_capture1",
        skills=["python", "react"],
        hours_per_week=10,
        weeks_available=12,
        team_size=2,
        compute=Compute.LAPTOP,
        goal=Goal.PORTFOLIO,
        interests=["education", "productivity"],
        profile_version=1,
    ),
    StudentProfile(
        user_id="u_capture2",
        skills=["javascript", "node", "sql"],
        hours_per_week=20,
        weeks_available=10,
        team_size=3,
        compute=Compute.LAPTOP,
        goal=Goal.STARTUP,
        interests=["finance", "small business"],
        profile_version=1,
    ),
    StudentProfile(
        user_id="u_capture3",
        skills=["java", "android"],
        hours_per_week=6,
        weeks_available=8,
        team_size=1,
        compute=Compute.LAPTOP,
        goal=Goal.COURSE_PROJECT,
        interests=["health", "games"],
        profile_version=1,
    ),
]
JUNK = re.compile(r"\b(ideas?|startup-ideas|awesome|list of|curated)\b", re.I)


class CaptureCtx(assess.Ctx):
    """M9's context, except score() records the request instead of calling M10."""

    def __init__(self, run_id: str, exclude_card: str, http: Any = httpx) -> None:
        super().__init__(run_id, http)
        self.exclude_card = exclude_card
        self.requests: list[ScoreRequest] = []
        self._lock = threading.Lock()

    def search(self, agent: str, query: str, k: int = 10) -> list[EvidenceItem]:
        return [e for e in super().search(agent, query, k) if e.card_id != self.exclude_card]

    def ask_json(self, agent: str, system: str, user: str) -> dict[str, Any] | None:
        if agent in SKIPPED_CALLS:
            return None
        return super().ask_json(agent, system, user)

    def score(
        self, dim: Dimension, idea: str, evidence: list[EvidenceItem], features: dict[str, float]
    ) -> DimensionScore:
        req = ScoreRequest(  # built exactly like assess.Ctx.score
            dimension=dim,
            rubric_version=f"{dim.value}@v1",
            idea=idea,
            evidence=evidence,
            features=features,
            run_id=self.run_id,
        )
        with self._lock:
            self.requests.append(req)
        return DimensionScore(
            dimension=dim,
            score=None,
            confidence=0.0,
            evidence_ids=[],
            features=features,
            rubric_version=req.rubric_version,
            model="capture",
            abstained=True,
            abstain_reason="captured, not scored",
        )


def idea_text(card: dict[str, Any]) -> str:
    name = re.sub(r"^(Show|Ask|Launch) HN:\s*", "", str(card.get("name") or "")).strip()
    body = (card.get("problem") or card.get("summary") or "").strip()
    return f"{name}\n{body}".strip()


def pick_cards(cards: list[dict[str, Any]], n: int, seed: int = 4032) -> list[dict[str, Any]]:
    """A deterministic, source-balanced sample of cards that read like real product ideas."""
    usable = [
        c
        for c in cards
        if len(idea_text(c)) >= 60 and not JUNK.search(f"{c.get('name')} {c.get('summary')}")
    ]
    rng = random.Random(seed)
    by_source: dict[str, list[dict[str, Any]]] = {}
    for c in sorted(usable, key=lambda c: c["id"]):
        by_source.setdefault(c["source"], []).append(c)
    for group in by_source.values():
        rng.shuffle(group)
    picked: list[dict[str, Any]] = []
    while len(picked) < n and any(by_source.values()):
        for src in sorted(by_source):
            if by_source[src] and len(picked) < n:
                picked.append(by_source[src].pop())
    return picked


def capture_one(card: dict[str, Any], profile: StudentProfile, http: Any = httpx) -> list[dict]:
    card_id = card["id"]
    ctx = CaptureCtx(f"run_capture{card_id[5:]}"[:40], card_id, http)
    idea = idea_text(card)
    _, d_ev = assess.demand(ctx, idea)
    _, m_ev, _ = assess.market(ctx, idea)
    assess.fit(ctx, idea, profile, m_ev + d_ev)
    assess.risk(ctx, idea)
    idea_id = "idea_" + card_id.removeprefix("card_")
    return [
        {"idea_id": idea_id, "idea_card_id": card_id, "request": r.model_dump(mode="json")}
        for r in ctx.requests
        if r.evidence  # a dimension with no evidence would only teach "abstain"
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cards", type=Path, help="data/snapshot/cards.jsonl.gz")
    ap.add_argument("out", type=Path)
    ap.add_argument("--ideas", type=int, default=70)
    args = ap.parse_args(argv)
    opener = gzip.open if args.cards.suffix == ".gz" else open
    with opener(args.cards, "rt", encoding="utf-8") as f:
        cards = [json.loads(line) for line in f if line.strip()]
    picked = pick_cards(cards, args.ideas)
    n = 0
    with args.out.open("w", encoding="utf-8") as out:
        for i, card in enumerate(picked):
            rows = capture_one(card, CAPTURE_PROFILES[i % len(CAPTURE_PROFILES)])
            for row in rows:
                out.write(json.dumps(row) + "\n")
            n += len(rows)
            print(f"{i + 1}/{len(picked)} {card['id']} ({card['source']}): {len(rows)} requests")
    print(f"wrote {n} requests for {len(picked)} ideas to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
