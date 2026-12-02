"""Day 5 flows with recorded responses: clarifying question, challenge inside Validate,
Discover (debate, drop, approval), and Challenge-a-claim (defended / removed)."""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx
import pytest
from idea_schemas import Dimension, TraceKind, TraceRecord
from idea_schemas.examples import EVIDENCE, PROFILE, SCORES, VERDICT, VERDICT_REQUEST
from src import critic, main

EV = [e.model_dump(mode="json") for e in EVIDENCE]
E0 = EVIDENCE[0].evidence_id  # "Export is slow" (hackernews)


def body(**kw: Any) -> main.StartRun:
    base = dict(
        run_id="run_1",
        kind="validate",
        user_id="u_1",
        idea_id="idea_5",
        version=1,
        title="t",
        text="lecture flashcards",
        profile=PROFILE,
        budget_usd=0.15,
        rubrics_version="r1",
    )
    return main.StartRun(**{**base, **kw})


class Fake:
    """Routes by path suffix; every handler can be overridden per test."""

    def __init__(self, **over: Any) -> None:
        self.patches: list[dict[str, Any]] = []
        self.traces: list[dict[str, Any]] = []
        self.calls: list[str] = []
        self.verdict_reqs: list[dict[str, Any]] = []
        self.h: dict[str, Any] = {
            "assess": lambda j: {
                "scores": [s.model_dump(mode="json") for s in SCORES],
                "gate_inputs": VERDICT_REQUEST.gate_inputs.model_dump(mode="json"),
                "evidence": EV,
                "llm_calls": 9,
                "tokens": 100,
            },
            "skeptic": lambda j: {"result": [], "llm_calls": 1, "tokens": 10},
            "check": None,  # M12 /check not deployed -> local fallback
            "verdict": lambda j: VERDICT.model_dump(mode="json"),
        }
        self.h.update(over)

    def _r(self, url: str, data: Any, status: int = 200) -> httpx.Response:
        return httpx.Response(status, json=data, request=httpx.Request("POST", url))

    def patch(self, url: str, json: dict[str, Any], timeout: Any) -> httpx.Response:
        self.patches.append(json)
        return self._r(url, {})

    def get(self, url: str, params: Any = None, timeout: Any = None) -> httpx.Response:
        key = url.rsplit("/", 1)[-1]
        self.calls.append("GET " + key)
        h = self.h.get("GET " + key)
        return self._r(url, h(params) if h else {}, 200 if h else 404)

    def post(self, url: str, json: Any, timeout: Any = None) -> httpx.Response:
        key = url.rsplit("/", 1)[-1]
        self.calls.append(key)
        if key == "trace":
            self.traces.append(json)
            return self._r(url, {}, 202)
        if key == "verdict":
            self.verdict_reqs.append(json)
        h = self.h.get(key)
        if h is None:
            return self._r(url, {}, 404)
        return self._r(url, h(json))


def states(f: Fake) -> list[str]:
    return [t["output"].split()[0] for t in f.traces if t["tool"] == "state"]


# ---------------------------------------------------------------- clarifying question


def _borderline() -> dict[str, Any]:
    g = VERDICT_REQUEST.gate_inputs.model_copy(update={"estimated_build_hours": 230})
    return g.model_dump(mode="json")  # 230 h vs 240 h available: within 15%


def test_borderline_feasibility_asks_and_uses_the_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    f = Fake(assess=lambda j: {**Fake().h["assess"](j), "gate_inputs": _borderline()})
    t = threading.Thread(target=main.run_validate, args=(body(),), kwargs={"http": f})
    t.start()
    for _ in range(100):
        if "run_1" in main._waits:
            break
        time.sleep(0.02)
    waiting = next(p for p in f.patches if p.get("status") == "waiting_for_answer")
    q = waiting["question"]
    assert q["affects"] == ["feasibility"]
    with pytest.raises(main.HTTPException):  # wrong question id is refused
        main.answer("run_1", main.AnswerRequest(question_id="q_other", answer="5"))
    main.answer("run_1", main.AnswerRequest(question_id=q["question_id"], answer="about 20 hours"))
    t.join(5)
    assert f.verdict_reqs[0]["profile"]["hours_per_week"] == 20.0
    assert "clarify" in states(f) and f.patches[-1]["status"] == "done"


def test_clear_cases_do_not_ask() -> None:
    f = Fake()
    assert main.run_validate(body(), http=f) is main.State.DONE
    assert not any(p.get("status") == "waiting_for_answer" for p in f.patches)


# ---------------------------------------------------------------- challenge inside Validate


def test_only_evidence_backed_objections_reach_the_verdict() -> None:
    objs = [
        {
            "dimension": "competition",
            "claim": "export is slow in existing tools",
            "evidence_ids": [E0],
            "fatal": False,
        },
        {
            "dimension": "demand_pain",
            "claim": "nobody wants flashcards from robots",
            "evidence_ids": [E0],
            "fatal": False,
        },
    ]
    f = Fake(skeptic=lambda j: {"result": objs, "llm_calls": 1, "tokens": 10})
    assert main.run_validate(body(), http=f) is main.State.DONE
    acc = f.verdict_reqs[0]["accepted_objections"]
    assert [a["claim"] for a in acc] == ["export is slow in existing tools"]
    critic_rec = next(t for t in f.traces if t["agent"] == "critic")
    assert "1 accepted" in critic_rec["output"] and "(local)" in critic_rec["output"]


def test_local_critic_rule() -> None:
    req = critic.CheckRequest(
        claims=[
            critic.Claim(claim_id="a", text="export is slow", evidence_ids=[E0]),
            critic.Claim(claim_id="b", text="export is slow", evidence_ids=["card_zz#c0"]),
            critic.Claim(claim_id="c", text="export is slow", evidence_ids=[]),
        ],
        evidence=EVIDENCE,
    )
    assert [v.supported for v in critic.local_check(req).results] == [True, False, False]


# ---------------------------------------------------------------- Discover


GAPS = [
    {
        "name": "study / lecture / exam",
        "complaint_count": 3,
        "product_count": 1,
        "gap_evidence": [E0],
    }
]


def discover_fake(ideas: list[dict[str, Any]], skeptic: Any) -> Fake:
    made = iter(range(1, 50))
    return Fake(
        **{
            "GET gaps": lambda p: GAPS,
            "GET evidence": lambda p: EV[:1],
            "search": lambda j: {"items": EV},
            "ideate": lambda j: {"result": ideas[: j["count"]], "llm_calls": 1, "tokens": 50},
            "gaps": lambda j: {
                "result": {**j["idea"], "details": "export is slow"},
                "llm_calls": 1,
                "tokens": 10,
            },
            "skeptic": skeptic,
            "ideas": lambda j: {"idea_id": f"idea_{next(made)}", "version": 1},
        }
    )


IDEAS = [
    {
        "title": "LectureCards",
        "one_liner": "flashcards from lectures",
        "niche": "edtech",
        "gap_evidence_ids": [E0],
        "reason": "students say export is slow",
    },
    {
        "title": "AnkiClone",
        "one_liner": "same as anki",
        "niche": "edtech",
        "gap_evidence_ids": [E0],
        "reason": "x",
    },
]


def _skeptic_kills_clone(j: dict[str, Any]) -> dict[str, Any]:
    if "AnkiClone" in j["idea_text"]:
        return {
            "result": [
                {
                    "dimension": "competition",
                    "fatal": True,
                    "evidence_ids": [E0],
                    "claim": "export is slow in this exact product already",
                }
            ],
            "llm_calls": 1,
            "tokens": 5,
        }
    return {"result": [], "llm_calls": 1, "tokens": 5}


def test_discover_drops_defeated_ideas_and_validates_survivors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, "MAX_LLM_CALLS", 200)
    f = discover_fake(IDEAS, _skeptic_kills_clone)
    state = main.run_discover(
        body(kind="discover", idea_id=None, version=None, count=2, niche="study"), http=f
    )
    assert state is main.State.DONE
    final = f.patches[-1]["discover"]
    assert [i["title"] for i in final["ideas"]] == ["LectureCards"]
    assert final["ideas"][0]["gap_evidence_ids"] == [E0] and final["ideas"][0]["rank"] == 1
    assert final["dropped"][0].startswith("AnkiClone")
    assert f.calls.count("ideate") >= 2  # a replacement was asked for after the drop
    assert {"gaps", "ideate", "debate", "validate_ideas", "rank", "done"} <= set(states(f))
    assert f.verdict_reqs[0]["accepted_objections"] == []  # debate result reused, no 2nd Skeptic


@pytest.mark.parametrize("approve", [True, False])
def test_discover_asks_before_going_over_budget(
    monkeypatch: pytest.MonkeyPatch, approve: bool
) -> None:
    monkeypatch.setattr(main, "MAX_LLM_CALLS", 10)  # 2 ideas x 12 calls will not fit
    two = [IDEAS[0], {**IDEAS[0], "title": "LectureCards Pro"}]
    f = discover_fake(two, lambda j: {"result": [], "llm_calls": 1, "tokens": 5})
    out: dict[str, Any] = {}
    t = threading.Thread(
        target=lambda: out.update(
            s=main.run_discover(body(kind="discover", idea_id=None, version=None, count=2), http=f)
        )
    )
    t.start()
    for _ in range(200):
        if "run_1" in main._waits:
            break
        time.sleep(0.02)
    ap = next(p for p in f.patches if p.get("status") == "waiting_for_approval")["approval"]
    assert "more model calls" in ap["action"]
    main.approve("run_1", main.ApproveRequest(approval_id=ap["approval_id"], approve=approve))
    t.join(5)
    if approve:
        assert out["s"] is main.State.DONE and len(f.patches[-1]["discover"]["ideas"]) == 2
    else:
        assert out["s"] is main.State.STOPPED and f.patches[-1]["status"] == "stopped_budget"
        assert "assess" not in f.calls


# ---------------------------------------------------------------- Challenge a claim (U8)


def challenge_fake() -> Fake:
    decision = TraceRecord(
        run_id="run_90",
        step_id=1,
        agent="verdict_engine",
        kind=TraceKind.DECISION,
        tool="verdict",
        input=VERDICT_REQUEST.model_dump_json(),
        output=VERDICT.model_dump_json(),
        ts="2026-12-02T10:00:00Z",
    )
    return Fake(
        **{
            "GET versions": lambda p: [
                {"version": 1, "text": "lecture cards", "verdict": VERDICT.model_dump(mode="json")}
            ],
            "GET trace": lambda p: {"records": [decision.model_dump(mode="json")]},
            "GET evidence": lambda p: EV,
            # new version, new run for the recomputed verdict
            "versions": lambda j: {"idea_id": "idea_5", "version": 2},
            "runs": lambda j: {"run_id": "run_91"},
            "verdict": lambda j: {
                **VERDICT.model_dump(mode="json"),
                "version": 2,
                "run_id": "run_91",
                "verdict": "PIVOT",
                "score": 66.0,
            },
        }
    )


def test_supported_claim_is_defended() -> None:
    f = challenge_fake()
    r = main.do_challenge(
        main.ChallengeBody(
            user_id="u_1",
            idea_id="idea_5",
            version=1,
            dimension=Dimension.DEMAND_PAIN,
            claim="users say export is slow",
        ),
        f,
    )
    assert r.outcome.value == "defended" and r.verdict.version == 1
    assert "versions" not in f.calls  # no new version


def test_unsupported_claim_is_removed_and_a_new_version_computed() -> None:
    f = challenge_fake()
    r = main.do_challenge(
        main.ChallengeBody(
            user_id="u_1",
            idea_id="idea_5",
            version=1,
            dimension=Dimension.DEMAND_PAIN,
            claim="robots dominate the hospitality market",
        ),
        f,
    )
    assert r.outcome.value == "removed" and r.verdict.version == 2
    sent = f.verdict_reqs[0]
    dp = next(s for s in sent["scores"] if s["dimension"] == "demand_pain")
    assert dp["abstained"] and dp["score"] is None and sent["version"] == 2
    assert sent["run_id"] == "run_91" and f.patches[-1]["status"] == "done"


# ---------------------------------------------------------------- Discover budget stop (#31 review)


THREE = [{**IDEAS[0], "title": t} for t in ("LectureCards", "SlideQuiz", "NoteDrill")]
NO_OBJECTIONS = {"result": [], "llm_calls": 1, "tokens": 5}


def _costed_assess(costs: list[float]) -> Any:
    it = iter(costs)

    def assess(j: dict[str, Any]) -> dict[str, Any]:
        return {**Fake().h["assess"](j), "cost_usd": next(it)}

    return assess


def _after_last(calls: list[str], name: str) -> list[str]:
    i = max(k for k, c in enumerate(calls) if c == name)
    return [c for c in calls[i + 1 :] if c != "trace"]


@pytest.mark.parametrize(
    ("costs", "assessed"),
    [([0.20, 0.0, 0.0], 1), ([0.10, 0.10, 0.0], 2)],  # budget_usd is 0.15
)
def test_discover_stops_at_the_first_over_budget_assessment(
    monkeypatch: pytest.MonkeyPatch, costs: list[float], assessed: int
) -> None:
    monkeypatch.setattr(main, "MAX_LLM_CALLS", 200)  # no approval: only the dollar budget bites
    f = discover_fake(THREE, lambda j: NO_OBJECTIONS)
    f.h["assess"] = _costed_assess(costs)
    state = main.run_discover(body(kind="discover", idea_id=None, version=None, count=3), http=f)
    assert state is main.State.STOPPED
    assert f.calls.count("assess") == assessed  # the third survivor is never assessed
    assert _after_last(f.calls, "assess") == []  # no M9 / model / verdict call after the stop
    last = f.patches[-1]
    assert last["status"] == "stopped_budget" and "over budget" in last["error"]
    assert last["spent_usd"] == pytest.approx(sum(costs[:assessed]))
    kept = last["discover"]["ideas"]
    assert len(kept) == assessed - 1  # ideas validated before the stop are kept, ranked
    assert last["discover"]["dropped"][-1].startswith(THREE[assessed - 1]["title"])
    assert states(f)[-1] == "stopped_budget"


def test_discover_over_budget_after_the_debate_validates_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, "MAX_LLM_CALLS", 200)
    f = discover_fake(THREE, lambda j: {**NO_OBJECTIONS, "cost_usd": 0.06})  # 3 x 0.06 > 0.15
    state = main.run_discover(body(kind="discover", idea_id=None, version=None, count=3), http=f)
    assert state is main.State.STOPPED
    assert "assess" not in f.calls and "ideas" not in f.calls
    assert f.patches[-1]["status"] == "stopped_budget"
    assert f.patches[-1]["discover"]["ideas"] == []
