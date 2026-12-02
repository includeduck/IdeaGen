"""Nightly harness with recorded service responses: retrieval scoring and gate, the verdict
confusion matrix, replay mismatches, drift against the previous report, and the exit code."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from idea_schemas import TraceKind, TraceRecord
from idea_schemas.examples import VERDICT, VERDICT_REQUEST
from src import cases, harness

CASES = [  # v01-v03 have been run (frozen requests); v04 has not
    {"id": "v01", "title": "a", "text": "a", "profile": "portfolio_10h", "label": "GO"},
    {"id": "v02", "title": "b", "text": "b", "profile": "startup_20h", "label": "NO-GO"},
    {"id": "v03", "title": "c", "text": "c", "profile": "course_6h"},
    {"id": "v04", "title": "d", "text": "d", "profile": "course_6h", "label": "GO"},
]


def frozen(case_id: str) -> dict[str, Any]:
    req = VERDICT_REQUEST.model_copy(update={"run_id": f"run_eval{case_id}"})
    return {"case_id": case_id, "request": req.model_dump(mode="json")}


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "retrieval").mkdir()
    (tmp_path / "verdict").mkdir()
    (tmp_path / "retrieval/queries.yaml").write_text(
        yaml.safe_dump(
            {
                "queries": [
                    {"id": "q1", "query": "a", "relevant": ["card_a", "card_b"]},
                    {"id": "q2", "query": "b", "relevant": ["card_c"]},
                    {"id": "q3", "query": "c", "relevant": []},  # unlabelled: skipped
                ]
            }
        )
    )
    (tmp_path / "retrieval/baseline.json").write_text(
        json.dumps({"recall@5": 0.75, "mrr@10": 0.75, "hit@1": 0.5})
    )
    (tmp_path / "verdict/labelled_set.yaml").write_text(yaml.safe_dump({"cases": CASES}))
    (tmp_path / "verdict/requests.jsonl").write_text(
        "".join(json.dumps(frozen(c)) + chr(10) for c in ("v01", "v02", "v03"))
    )
    monkeypatch.setattr(harness, "DATA", tmp_path)
    monkeypatch.setattr(harness, "MIN_LABELLED", 2)
    return tmp_path


DECISION = TraceRecord(
    run_id="run_90",
    step_id=1,
    agent="verdict_engine",
    kind=TraceKind.DECISION,
    tool="verdict",
    input=VERDICT_REQUEST.model_dump_json(),
    output=VERDICT.model_dump_json(),
    ts="2026-12-02T10:00:00Z",
).model_dump(mode="json")


class Fake:
    def __init__(self, ranked: dict[str, list[str]], engine: dict[str, str], replay_score: float):
        self.ranked, self.engine, self.replay_score = ranked, engine, replay_score
        self.stored: list[dict[str, Any]] = []
        self.previous: list[dict[str, Any]] = []

    def _r(self, data: Any, status: int = 200) -> httpx.Response:
        return httpx.Response(status, json=data, request=httpx.Request("GET", "http://x"))

    def post(self, url: str, json: Any, timeout: Any = None) -> httpx.Response:
        if url.endswith("/search"):
            ids = self.ranked[json["query"]]
            return self._r({"items": [{"card_id": i} for i in ids]})
        if url.endswith("/verdict"):
            if json["run_id"] == "run_90":
                return self._r({**VERDICT.model_dump(mode="json"), "score": self.replay_score})
            case = json["run_id"].removeprefix("run_eval")
            return self._r({"verdict": self.engine[case]})
        if url.endswith("/eval/reports"):
            self.stored.append(json)
            return self._r({}, 201)
        raise AssertionError(url)

    def get(self, url: str, params: Any = None, timeout: Any = None) -> httpx.Response:
        if url.endswith("/eval/reports"):
            return self._r(self.previous)
        if url.endswith("/runs"):
            row = {"run_id": "run_90", "cost_usd": 0.0, "llm_calls": 9, "errors": 0}
            return self._r([{**row, "fallbacks": 1}, {**row, "run_id": "run_91", "fallbacks": 0}])
        if url.endswith("/runs/run_90/trace"):
            return self._r({"records": [DECISION]})
        if url.endswith("/trace"):
            return self._r({}, 404)
        if url.endswith("/stats"):
            return self._r({"per_source": [{"source": "hackernews", "pct_fetched_last_30d": 5}]})
        raise AssertionError(url)


GOOD = {"a": ["card_a", "card_x", "card_b"], "b": ["card_c"]}


def test_a_healthy_night_passes_and_is_stored(data: Path) -> None:
    f = Fake(GOOD, {"v01": "GO", "v02": "NO-GO", "v03": "PIVOT"}, VERDICT.score)
    r = harness.run(f)
    assert r["ok"], harness.summary(r)
    assert r["retrieval"]["queries"] == 2
    assert r["retrieval"]["metrics"] == {"recall@5": 1.0, "mrr@10": 1.0, "hit@1": 1.0}
    v = r["verdict"]
    assert v["cases"] == 4 and v["run"] == 3 and v["labelled"] == 2  # v04 not run yet
    assert v["confusion"]["accuracy"] == 1.0
    assert r["replay"] == {"replayed": 1, "mismatches": [], "ok": True}
    assert r["drift"]["runs"]["fallback_rate"] == 0.5
    assert any("hackernews" in w for w in r["drift"]["warnings"])  # stale source
    assert f.stored == [r]


def test_regressions_fail_the_night(data: Path) -> None:
    f = Fake(
        {"a": ["card_x", "card_y"], "b": ["card_c"]},
        {"v01": "PIVOT", "v02": "NO-GO", "v03": "GO"},
        VERDICT.score - 3,
    )
    f.previous = [
        {
            "verdict": {"predicted": {"v01": "GO", "v02": "NO-GO", "v03": "PIVOT"}},
            "retrieval": {"metrics": {"recall@5": 1.0, "mrr@10": 1.0, "hit@1": 1.0}},
        }
    ]
    r = harness.run(f)
    assert not r["ok"]
    assert r["retrieval"]["regressed"] == ["recall@5", "mrr@10"]
    assert r["verdict"]["confusion"]["accuracy"] == 0.5 and not r["verdict"]["ok"]
    assert r["verdict"]["confusion"]["matrix"]["GO"]["PIVOT"] == 1
    assert "score" in r["replay"]["mismatches"][0]["differences"]
    assert r["drift"]["verdict_changes"] == {"v01": ["GO", "PIVOT"], "v03": ["PIVOT", "GO"]}
    assert r["drift"]["retrieval_delta"]["recall@5"] == -0.5
    assert "FAIL" in harness.summary(r) and "REGRESSED" in harness.summary(r)


def test_few_labels_are_reported_but_not_gated(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(harness, "MIN_LABELLED", 10)
    f = Fake(GOOD, {"v01": "NO-GO", "v02": "GO", "v03": "GO"}, VERDICT.score)
    r = harness.run(f, store=False)
    assert r["verdict"]["confusion"]["accuracy"] == 0.0 and r["verdict"]["ok"]
    assert "not gated" in r["verdict"]["note"] and f.stored == []


def test_a_broken_check_is_a_failure_not_a_crash(data: Path) -> None:
    f = Fake(GOOD, {}, VERDICT.score)  # verdict lookups raise KeyError
    r = harness.run(f, store=False)
    assert not r["ok"] and "KeyError" in r["verdict"]["error"]
    assert r["retrieval"]["ok"] and "drift skipped" in r["drift"]["warnings"][0]


def test_the_real_tuning_set_is_well_formed_and_excluded_from_training() -> None:
    root = Path(__file__).resolve().parents[3]
    all_cases = cases.load(root / "eval/verdict/labelled_set.yaml")
    assert len(all_cases) >= 30 and len({c["id"] for c in all_cases}) == len(all_cases)
    ids = (root / "eval/verdict/labelled_idea_ids.txt").read_text().split()
    assert ids == [c["idea_id"] for c in all_cases]  # the M10t exclusion list matches the set
    for c in all_cases:
        assert c["profile"] in cases.PROFILES and c["title"] and c["text"]
        assert c.get("label") in (None, *cases.LABELS)
        if "request" in c:
            assert cases.to_request(c).idea_id == c["idea_id"]


def test_go_on_nogo_is_counted_on_its_own() -> None:
    c = cases.confusion([("NO-GO", "GO"), ("NO-GO", "NO-GO"), ("GO", "GO"), ("PIVOT", "GO")])
    assert c["go_on_nogo"] == 1 and c["go_on_nogo_rate"] == 0.5 and c["accuracy"] == 0.5
    assert "GO-on-NO-GO=1" in cases.format_matrix(c)
