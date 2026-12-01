from __future__ import annotations

from typing import Any

import httpx
import pytest
from idea_schemas.examples import PROFILE, VERDICT
from src import main


def _body() -> main.StartRun:
    return main.StartRun(
        run_id="run_1",
        kind="validate",
        idea_id="idea_1",
        version=1,
        title="t",
        text="t",
        profile=PROFILE,
        budget_usd=0.15,
        rubrics_version="r1",
    )


def test_build_request_is_a_valid_verdict_request() -> None:
    req = main.build_request(_body())
    assert len(req.scores) == 6
    assert all(s.model == "stub@v0" for s in req.scores)
    assert req.gate_inputs.estimated_build_hours == PROFILE.available_hours * 0.5


class FakeClient:
    def __init__(self, verdict_status: int = 200) -> None:
        self.patches: list[dict[str, Any]] = []
        self.verdict_status = verdict_status

    def __enter__(self) -> FakeClient:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def patch(self, url: str, json: dict[str, Any]) -> httpx.Response:
        self.patches.append(json)
        return httpx.Response(200, request=httpx.Request("PATCH", url))

    def post(self, url: str, json: dict[str, Any]) -> httpx.Response:
        req = httpx.Request("POST", url)
        if self.verdict_status != 200:
            return httpx.Response(self.verdict_status, request=req)
        v = VERDICT.model_copy(update={"idea_id": "idea_1", "run_id": "run_1"})
        return httpx.Response(200, json=v.model_dump(mode="json"), request=req)


@pytest.mark.parametrize(("status", "final"), [(200, "done"), (503, "failed")])
def test_run_ends_done_or_failed(monkeypatch: pytest.MonkeyPatch, status: int, final: str) -> None:
    fake = FakeClient(status)
    monkeypatch.setattr(main.httpx, "Client", lambda **_: fake)
    main._run_validate(_body())
    assert fake.patches[0] == {"status": "running"}
    assert fake.patches[-1]["status"] == final
    if final == "done":
        assert fake.patches[-1]["verdict"]["verdict"] == "GO"
    else:
        assert "503" in fake.patches[-1]["error"]
