"""Validate state machine with recorded responses from M2, M9, M11 and M13."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from idea_schemas.examples import PROFILE, SCORES, VERDICT, VERDICT_REQUEST
from src import main


def body(**kw: Any) -> main.StartRun:
    base = dict(
        run_id="run_1",
        kind="validate",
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
    def __init__(self, assess: dict[str, Any] | None = None, verdict_status: int = 200) -> None:
        self.patches: list[dict[str, Any]] = []
        self.traces: list[dict[str, Any]] = []
        self.assess = assess or {
            "scores": [s.model_dump(mode="json") for s in SCORES],
            "gate_inputs": VERDICT_REQUEST.gate_inputs.model_dump(mode="json"),
            "evidence": [],
            "llm_calls": 9,
            "tokens": 4000,
        }
        self.verdict_status = verdict_status
        self.verdict_requests: list[dict[str, Any]] = []

    def patch(self, url: str, json: dict[str, Any], timeout: Any) -> httpx.Response:
        self.patches.append(json)
        return httpx.Response(200, request=httpx.Request("PATCH", url))

    def post(self, url: str, json: dict[str, Any], timeout: Any) -> httpx.Response:
        req = httpx.Request("POST", url)
        if url.endswith("/trace"):
            self.traces.append(json)
            return httpx.Response(202, request=req)
        if url.endswith("/assess"):
            return httpx.Response(200, json=self.assess, request=req)
        if url.endswith("/verdict"):
            self.verdict_requests.append(json)
            if self.verdict_status != 200:
                return httpx.Response(self.verdict_status, request=req)
            return httpx.Response(200, json=VERDICT.model_dump(mode="json"), request=req)
        raise AssertionError(url)


def states(fake: Fake) -> list[str]:
    return [t["output"].split()[0] for t in fake.traces if t["tool"] == "state"]


def test_happy_path_walks_every_state_and_records_a_replayable_decision() -> None:
    fake = Fake()
    assert main.run_validate(body(), http=fake) is main.State.DONE
    assert states(fake) == ["intake", "assess", "budget_check", "verdict", "card", "done"]
    assert fake.patches[0] == {"status": "running"} and fake.patches[-1]["status"] == "done"
    assert fake.patches[-1]["verdict"]["verdict"] == "GO"
    req = fake.verdict_requests[0]
    assert req["gate_inputs"] == VERDICT_REQUEST.gate_inputs.model_dump(mode="json")
    decision = next(t for t in fake.traces if t["tool"] == "verdict")
    assert decision["kind"] == "decision" and '"idea_id":"idea_5"' in decision["input"]
    assert [t["step_id"] for t in fake.traces] == list(range(1, len(fake.traces) + 1))


@pytest.mark.parametrize("over", [{"llm_calls": 41}, {"tokens": 999_999}, {"cost_usd": 0.16}])
def test_over_budget_stops_before_the_verdict(over: dict[str, float]) -> None:
    fake = Fake()
    fake.assess = {**fake.assess, **over}
    assert main.run_validate(body(), http=fake) is main.State.STOPPED
    assert fake.verdict_requests == []
    assert fake.patches[-1]["status"] == "stopped_budget"
    assert "over budget" in fake.patches[-1]["error"]


def test_model_cost_is_counted_against_the_dollar_budget() -> None:
    """budget_usd is 0.15: $0.16 of model cost stops the run before M11, $0.14 does not."""
    over = Fake()
    over.assess = {**over.assess, "cost_usd": 0.16}
    assert main.run_validate(body(), http=over) is main.State.STOPPED
    assert over.verdict_requests == []
    assert over.patches[-1]["spent_usd"] == 0.16
    assert "$0.1600 > budget $0.15" in over.patches[-1]["error"]

    under = Fake()
    under.assess = {**under.assess, "cost_usd": 0.14}
    assert main.run_validate(body(), http=under) is main.State.DONE
    assert len(under.verdict_requests) == 1 and under.patches[-1]["spent_usd"] == 0.14


def test_a_failing_service_ends_the_run_as_failed_with_the_reason() -> None:
    fake = Fake(verdict_status=503)
    assert main.run_validate(body(), http=fake) is main.State.FAILED
    assert fake.patches[-1]["status"] == "failed" and "503" in fake.patches[-1]["error"]
    assert states(fake)[-1] == "failed"
