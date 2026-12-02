"""M9 with recorded KB / scorer / model responses: six scores in Dimension order, gate inputs
from the scorers' facts, abstention when a dependency is down, no invented duplicates."""

from __future__ import annotations

import json
from typing import Any

import httpx
from idea_schemas import Dimension
from idea_schemas.examples import EVIDENCE, PROFILE
from src import assess

ITEMS = [e.model_copy(update={"relevance": 2.0}).model_dump(mode="json") for e in EVIDENCE]


class FakeHTTP:
    def __init__(self, llm: dict[str, dict[str, Any]], kb_down: bool = False) -> None:
        self.llm = llm
        self.kb_down = kb_down
        self.calls: list[str] = []

    def post(self, url: str, json: dict[str, Any], timeout: Any = None) -> httpx.Response:
        req = httpx.Request("POST", url)
        self.calls.append(url.rsplit("/", 1)[-1])
        if url.endswith("/search"):
            if self.kb_down:
                return httpx.Response(503, request=req)
            return httpx.Response(200, json={"items": ITEMS}, request=req)
        if url.endswith("/score"):
            dim = json["dimension"]
            body = {
                "dimension": dim,
                "score": 3.0,
                "confidence": 0.7,
                "evidence_ids": [ITEMS[0]["evidence_id"]],
                "features": json["features"],
                "rubric_version": json["rubric_version"],
                "model": "hosted:x",
            }
            if not json["evidence"]:
                body.update(
                    score=None,
                    confidence=0.0,
                    evidence_ids=[],
                    abstained=True,
                    abstain_reason="no evidence",
                )
            usage = {"X-LLM-Calls": "0", "X-LLM-Tokens": "0", "X-LLM-Cost-USD": "0"}
            if json["evidence"]:  # one model call (two for demand: a retry), $0.002 each
                n = 2 if dim == "demand_pain" else 1
                usage = {
                    "X-LLM-Calls": str(n),
                    "X-LLM-Tokens": str(120 * n),
                    "X-LLM-Cost-USD": f"{0.002 * n:.6f}",
                }
            return httpx.Response(200, json=body, headers=usage, request=req)
        if url.endswith("/llm/chat"):
            system = json["messages"][0]["content"]
            key = next(k for k in self.llm if k in system)
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "model": "m",
                    "content": _dumps(self.llm[key]),
                    "tokens_in": 50,
                    "tokens_out": 10,
                    "cost_usd": 0.001,
                },
                request=req,
            )
        return httpx.Response(202, request=req)  # agentops /trace


def _dumps(x: Any) -> str:
    return json.dumps(x)


LLM = {
    "duplicate": {"duplicate_of": None, "evidence_id": None},
    "Estimate the effort": {
        "estimated_build_hours": 180,
        "skills_needed": ["python", "react", "asr"],
    },
    "hard blockers": {"blockers": []},
}


def test_six_scores_and_gate_inputs() -> None:
    http = FakeHTTP(LLM)
    a = assess.assess(
        "run_t", "Lecture cards", "Flashcards from lecture recordings", PROFILE, http=http
    )
    assert [s.dimension for s in a.scores] == list(Dimension)
    g = a.gate_inputs
    assert g.estimated_build_hours == 180 and g.risk_blockers == [] and g.duplicate_of is None
    assert g.n_sources == 1 and g.n_platforms == 1  # only the one cited card counts
    feas = next(s for s in a.scores if s.dimension is Dimension.FEASIBILITY)
    assert feas.features["hours_margin"] == PROFILE.available_hours - 180
    assert feas.features["skill_overlap"] == round(2 / 3, 2)  # python, react of 3 needed
    assert http.calls.count("score") == 6 and http.calls.count("chat") == 3
    # scorer usage comes from its X-LLM-* headers: 6 scorings, one retried
    assert a.llm_calls == 7 + 3 and a.tokens == 7 * 120 + 3 * 60
    assert a.cost_usd == round(7 * 0.002 + 3 * 0.001, 6)


def test_blockers_and_duplicates_need_real_evidence() -> None:
    llm = {
        **LLM,
        "duplicate": {"duplicate_of": "Quizlet", "evidence_id": "card_invented#c9"},
        "hard blockers": {"blockers": ["needs a medical licence", "  "]},
    }
    a = assess.assess("run_t", "x", "y", PROFILE, http=FakeHTTP(llm))
    assert a.gate_inputs.duplicate_of is None  # cited id was not among the products shown
    assert a.gate_inputs.risk_blockers == ["needs a medical licence"]

    ok_id = ITEMS[1]["evidence_id"]
    llm["duplicate"] = {"duplicate_of": "Quizlet", "evidence_id": ok_id}
    a = assess.assess("run_t", "x", "y", PROFILE, http=FakeHTTP(llm))
    assert a.gate_inputs.duplicate_of == "Quizlet"


def test_kb_down_means_every_evidence_scorer_abstains() -> None:
    a = assess.assess("run_t", "x", "y", PROFILE, http=FakeHTTP(LLM, kb_down=True))
    assert all(s.abstained for s in a.scores)
    assert a.gate_inputs.n_sources == 0  # -> the evidence gate gives INSUFFICIENT_EVIDENCE


# ---------------------------------------------------------------- M10t capture (issue #15)


def test_capture_records_the_same_requests_m9_sends_minus_the_ideas_own_card() -> None:
    from src import capture

    own = ITEMS[0]["card_id"]
    card = {"id": own, "source": "yc", "name": "Lecture cards", "summary": "x" * 80}

    class LiveHTTP(FakeHTTP):
        """Records what a live assess() would POST to M10, for comparison."""

        def __init__(self) -> None:
            super().__init__(LLM)
            self.sent: list[dict[str, Any]] = []

        def post(self, url: str, json: dict[str, Any], timeout: Any = None) -> httpx.Response:
            if url.endswith("/score"):
                self.sent.append(json)
            return super().post(url, json, timeout)

    rows = capture.capture_one(card, PROFILE, http=FakeHTTP(LLM))
    live = LiveHTTP()
    assess.assess("run_capture", "Lecture cards", "x" * 80, PROFILE, http=live)
    assert {r["request"]["dimension"] for r in rows} <= {d.value for d in Dimension}
    assert all(r["idea_id"] == "idea_" + own[5:] and r["idea_card_id"] == own for r in rows)
    for r in rows:  # the idea's own card never appears in its evidence
        assert own not in {e["card_id"] for e in r["request"]["evidence"]}
        twin = next(s for s in live.sent if s["dimension"] == r["request"]["dimension"])
        assert r["request"]["features"].keys() == twin["features"].keys()
        assert r["request"]["rubric_version"] == twin["rubric_version"]


def test_capture_skips_gate_only_model_calls_and_picks_real_ideas() -> None:
    from src import capture

    http = FakeHTTP(LLM)
    capture.capture_one(
        {"id": "card_zz1", "source": "hackernews", "name": "Show HN: X", "summary": "y" * 80},
        PROFILE,
        http=http,
    )
    assert http.calls.count("chat") == 1  # feasibility estimator only
    cards = [
        {"id": f"card_{i:03d}", "source": s, "name": n, "summary": "a real product summary " * 4}
        for i, (s, n) in enumerate(
            [
                ("yc", "Acme payroll"),
                ("github", "awesome-startup-ideas"),
                ("hackernews", "Show HN: Foo"),
            ]
            * 5
        )
    ]
    picked = capture.pick_cards(cards, 6)
    assert len(picked) == 6 and not any("ideas" in c["name"] for c in picked)
    assert {c["source"] for c in picked} == {"yc", "hackernews"}
    assert picked == capture.pick_cards(cards, 6)  # deterministic


def test_risk_flags_on_an_idea_about_children_do_not_crash() -> None:
    """Regression: RISKY has a group (child(ren)?), so findall returned tuples and every idea
    mentioning children crashed M9 (found by the M10t capture)."""
    ctx = assess.Ctx("run_t", FakeHTTP(LLM))
    scores, _, _ = assess.risk(ctx, "A reading app for children and kids with payment features")
    assert scores[0].features["risk_flags"] == 3  # children, kids, payment
