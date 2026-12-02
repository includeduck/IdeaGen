"""M13 trace store, summaries, metrics, and replay of a recorded decision."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from idea_schemas import TraceKind, TraceRecord
from idea_schemas.examples import VERDICT, VERDICT_REQUEST
from src import main, replay


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(main, "TRACES_DIR", tmp_path)
    yield TestClient(main.app)


def rec(step: int, **kw: Any) -> dict[str, Any]:
    base = {
        "run_id": "run_90",
        "step_id": step,
        "agent": "demand_scorer",
        "kind": "llm_call",
        "tool": "score",
        "tokens_in": 100,
        "tokens_out": 20,
        "cost_usd": 0.0,
        "latency_ms": 900,
        "ts": f"2026-12-02T10:00:0{step}Z",
    }
    return {**base, **kw}


def test_store_read_and_summarise(client: TestClient) -> None:
    assert client.get("/ready").json()["ready"] is True
    for r in (rec(1), rec(2, agent="risk_scorer", fallback=True), rec(3, error="timeout")):
        assert client.post("/trace", json=r).status_code == 202
    t = client.get("/runs/run_90/trace").json()
    assert [r["step_id"] for r in t["records"]] == [1, 2, 3]
    assert t["total_latency_ms"] == 2700
    s = client.get("/runs").json()[0]
    assert s == {
        **s,
        "run_id": "run_90",
        "steps": 3,
        "llm_calls": 3,
        "tokens": 360,
        "fallbacks": 1,
        "errors": 1,
    }
    m = client.get("/metrics").text
    assert 'agent_fallbacks_total{agent="risk_scorer"} 1.0' in m
    assert 'agent_tokens_total{agent="demand_scorer",direction="in"} 200.0' in m


def test_bad_or_unknown_run_ids(client: TestClient) -> None:
    assert client.get("/runs/run_nope/trace").status_code == 404
    assert client.get("/runs/..%2Fetc/trace").status_code in (404, 422)
    bad = rec(1, run_id="../etc")
    assert client.post("/trace", json=bad).status_code == 422


def test_replay_reproduces_the_recorded_verdict(client: TestClient) -> None:
    decision = TraceRecord(
        run_id="run_90",
        step_id=9,
        agent="verdict_engine",
        kind=TraceKind.DECISION,
        tool="verdict",
        input=VERDICT_REQUEST.model_dump_json(),
        output=VERDICT.model_dump_json(),
        ts="2026-12-02T10:00:09Z",
    )
    client.post("/trace", json=decision.model_dump(mode="json"))

    class M11:
        def __init__(self, verdict: dict[str, Any]) -> None:
            self.verdict = verdict

        def post(self, url: str, json: dict[str, Any], timeout: float) -> httpx.Response:
            assert url.endswith("/verdict") and json["idea_id"] == "idea_5"
            return httpx.Response(200, json=self.verdict, request=httpx.Request("POST", url))

    same = VERDICT.model_dump(mode="json")
    assert replay.replay("run_90", http=M11(same))["identical"] is True
    changed = {**same, "score": 66.0, "verdict": "PIVOT"}
    out = replay.replay("run_90", http=M11(changed))
    assert out["identical"] is False and out["differences"]["verdict"] == ("GO", "PIVOT")


def test_eval_reports_are_stored_newest_first_and_shown(client: TestClient) -> None:
    assert "No evaluation has run yet" in client.get("/dashboard").text
    old = {"ts": "2026-12-01T02:00:00+00:00", "ok": True, "retrieval": {}, "verdict": {}}
    new = {
        "ts": "2026-12-02T02:00:00+00:00",
        "ok": False,
        "retrieval": {"ok": True, "metrics": {"recall@5": 0.6}, "baseline": {"recall@5": 0.56}},
        "verdict": {
            "ok": True,
            "cases": 30,
            "labelled": 0,
            "note": None,
            "confusion": {"n": 0, "accuracy": None, "macro_f1": None, "matrix": {"GO": {"GO": 0}}},
        },
        "replay": {"ok": False, "replayed": 3, "mismatches": [{"run_id": "run_1"}]},
        "drift": {"warnings": ["<script>x</script> is stale"]},
    }
    for r in (old, new):
        assert client.post("/eval/reports", json=r).status_code == 201
    got = client.get("/eval/reports", params={"limit": 1}).json()
    assert [x["ts"] for x in got] == [new["ts"]]
    page = client.get("/dashboard").text
    assert "FAIL" in page and "0.56" in page and "3 recorded decisions" in page
    assert "<script>" not in page  # report text is escaped
    assert client.post("/eval/reports", json={"ok": True}).status_code == 422
    assert "eval_last_ok 0.0" in client.get("/metrics").text
