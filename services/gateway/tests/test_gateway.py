"""Gateway tests with M2 and M3 replaced by in-memory fakes (httpx.MockTransport)."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 32)

from fastapi.testclient import TestClient  # noqa: E402
from idea_schemas.examples import VERDICT  # noqa: E402
from src import clients, ratelimit  # noqa: E402
from src.main import app  # noqa: E402

T = "2026-12-02T09:00:00Z"


class FakeM2:
    def __init__(self) -> None:
        self.users: dict[str, dict[str, Any]] = {}
        self.profiles: dict[str, dict[str, Any]] = {}
        self.runs: dict[str, dict[str, Any]] = {}
        self.ideas: dict[str, str] = {}
        self.versions: dict[str, list[dict[str, Any]]] = {}

    def handle(self, req: httpx.Request) -> httpx.Response:
        p, m = req.url.path, req.method
        body = json.loads(req.content) if req.content else {}
        if (m, p) == ("POST", "/users"):
            if any(u["email"] == body["email"] for u in self.users.values()):
                return httpx.Response(409, json={"detail": "email already registered"})
            uid = f"u_{len(self.users) + 1}"
            self.users[uid] = {"id": uid, **body}
            return httpx.Response(201, json={"id": uid, "email": body["email"]})
        if (m, p) == ("POST", "/users/lookup"):
            for u in self.users.values():
                if u["email"] == body["email"]:
                    return httpx.Response(200, json=u)
            return httpx.Response(404, json={"detail": "user"})
        if p.startswith("/profiles/"):
            uid = p.split("/")[-1]
            if m == "PUT":
                v = self.profiles.get(uid, {}).get("profile_version", 0) + 1
                self.profiles[uid] = {"user_id": uid, **body, "profile_version": v}
            if uid not in self.profiles:
                return httpx.Response(404, json={"detail": "profile"})
            return httpx.Response(200, json=self.profiles[uid])
        if (m, p) == ("POST", "/ideas"):
            iid = f"idea_{len(self.ideas) + 1}"
            self.ideas[iid] = body["user_id"]
            self._version(iid, body["text"], "")
            return httpx.Response(201, json={"idea_id": iid, "version": 1})
        if p.startswith("/ideas/") and p.endswith("/versions"):
            iid = p.split("/")[2]
            if m == "POST":
                v = self._version(iid, body["text"], body.get("change_note", ""))
                return httpx.Response(201, json={"idea_id": iid, "version": v})
            return httpx.Response(200, json=self.versions.get(iid, []))
        if p.endswith("/owner"):
            key = p.split("/")[2]
            owner = self.ideas.get(key) or self.runs.get(key, {}).get("user_id")
            return httpx.Response(200 if owner else 404, json={"user_id": owner})
        if (m, p) == ("POST", "/runs"):
            rid = f"run_{len(self.runs) + 1}"
            self.runs[rid] = {
                "user_id": body["user_id"],
                "run_id": rid,
                "kind": body.get("kind", "validate"),
                "status": "done",
                "idea_id": body.get("idea_id"),
                "version": 1,
                "created_at": T,
                "updated_at": T,
                "budget_usd": 0.15,
                "spent_usd": 0.0,
                "verdict": VERDICT.model_copy(update={"run_id": rid}).model_dump(mode="json"),
            }
            return httpx.Response(
                201, json={k: v for k, v in self.runs[rid].items() if k != "user_id"}
            )
        if m == "GET" and p.startswith("/runs/"):
            r = self.runs[p.split("/")[2]]
            return httpx.Response(200, json={k: v for k, v in r.items() if k != "user_id"})
        if p == "/ready":
            return httpx.Response(200, json={"ready": True})
        return httpx.Response(500, json={"detail": f"unexpected {m} {p}"})

    def _version(self, iid: str, text: str, note: str) -> int:
        vs = self.versions.setdefault(iid, [])
        v = len(vs) + 1
        verdict = VERDICT.model_copy(update={"idea_id": iid, "version": v}).model_dump(mode="json")
        vs.append(
            {
                "idea_id": iid,
                "version": v,
                "text": text,
                "change_note": note,
                "created_at": T,
                "verdict": verdict,
            }
        )
        return v


@pytest.fixture
def env() -> Iterator[tuple[TestClient, FakeM2, list[dict[str, Any]]]]:
    m2, started = FakeM2(), []

    def m3(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/ready":
            return httpx.Response(200)
        body = json.loads(req.content)
        started.append({"_path": req.url.path, **body})
        if req.url.path == "/challenge":
            v = VERDICT.model_copy(update={"idea_id": body["idea_id"], "version": 2})
            return httpx.Response(
                200,
                json={
                    "outcome": "removed",
                    "reason": "unsupported",
                    "evidence_ids": [],
                    "verdict": v.model_dump(mode="json"),
                },
            )
        return httpx.Response(202, json={"status": "queued"})

    clients.profile._client = httpx.Client(
        transport=httpx.MockTransport(m2.handle), base_url="http://m2"
    )
    clients.orchestrator._client = httpx.Client(
        transport=httpx.MockTransport(m3), base_url="http://m3"
    )
    ratelimit.general._buckets.clear()
    ratelimit.runs._buckets.clear()
    yield TestClient(app), m2, started
    clients.profile._client = clients.orchestrator._client = None


def _login(tc: TestClient, email: str = "a@example.com") -> dict[str, str]:
    r = tc.post("/auth/register", json={"email": email, "password": "correct-horse"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


PROFILE = {
    "skills": ["python"],
    "hours_per_week": 10,
    "weeks_available": 12,
    "team_size": 2,
    "goal": "portfolio",
}


def test_register_login_and_password_is_hashed(env: Any) -> None:
    tc, m2, _ = env
    _login(tc)
    stored = next(iter(m2.users.values()))["password_hash"]
    assert stored.startswith("$argon2id$") and "correct-horse" not in stored
    assert (
        tc.post(
            "/auth/login", json={"email": "a@example.com", "password": "correct-horse"}
        ).status_code
        == 200
    )
    bad = tc.post("/auth/login", json={"email": "a@example.com", "password": "wrong"})
    assert bad.status_code == 401 and bad.json()["error"] == "unauthorized"
    assert (
        tc.post(
            "/auth/register", json={"email": "a@example.com", "password": "another-pw"}
        ).status_code
        == 409
    )


def test_auth_required_and_validation(env: Any) -> None:
    tc, _, _ = env
    assert tc.get("/profile").status_code == 401
    assert tc.get("/profile", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert (
        tc.post(
            "/auth/register", json={"email": "not-an-email", "password": "12345678"}
        ).status_code
        == 422
    )
    h = _login(tc)
    assert tc.put("/profile", json={**PROFILE, "hours_per_week": -1}, headers=h).status_code == 422


def test_validate_needs_profile_then_starts_run(env: Any) -> None:
    tc, _, started = env
    h = _login(tc)
    body = {"title": "Lecture cards", "description": "Flashcards from my own lectures"}
    assert tc.post("/validate", json=body, headers=h).status_code == 409
    assert tc.put("/profile", json=PROFILE, headers=h).json()["profile_version"] == 1
    r = tc.post("/validate", json=body, headers=h)
    assert r.status_code == 202 and r.json()["run_id"] == "run_1"
    assert started[0]["profile"]["goal"] == "portfolio" and started[0]["idea_id"] == "idea_1"
    run = tc.get("/runs/run_1", headers=h).json()
    assert run["verdict"]["score"] == 70.5


def test_other_users_cannot_see_my_run(env: Any) -> None:
    tc, _, _ = env
    h = _login(tc)
    tc.put("/profile", json=PROFILE, headers=h)
    tc.post("/validate", json={"title": "Mine", "description": "my private idea text"}, headers=h)
    other = _login(tc, "b@example.com")
    assert tc.get("/runs/run_1", headers=other).status_code == 404


def test_sse_stream_for_finished_run(env: Any) -> None:
    tc, _, _ = env
    h = _login(tc)
    tc.put("/profile", json=PROFILE, headers=h)
    tc.post("/validate", json={"title": "Mine", "description": "my private idea text"}, headers=h)
    token = h["Authorization"].split()[1]
    with tc.stream("GET", f"/runs/run_1/events?access_token={token}") as r:
        text = "".join(r.iter_text())
    kinds = [line.split(": ", 1)[1] for line in text.splitlines() if line.startswith("event: ")]
    assert kinds == ["run_started", "decision", "verdict", "run_finished"]
    with tc.stream("GET", "/runs/run_1/events", headers={**h, "Last-Event-ID": "1"}) as r:
        resumed = "".join(r.iter_text())
    assert "event: run_started" not in resumed and "event: run_finished" in resumed


def test_run_rate_limit(env: Any) -> None:
    tc, _, _ = env
    h = _login(tc)
    tc.put("/profile", json=PROFILE, headers=h)
    body = {"title": "Rate test", "description": "checking the run rate limit"}
    codes = [tc.post("/validate", json=body, headers=h).status_code for _ in range(5)]
    assert codes[:3] == [202, 202, 202] and codes[3] == 429


def test_metrics(env: Any) -> None:
    tc, _, _ = env
    _login(tc)
    m = tc.get("/metrics")
    assert m.status_code == 200 and "gateway_requests_total" in m.text


def test_token_bucket_refills() -> None:
    lim = ratelimit.RateLimiter(rate_per_min=60, burst=2)
    assert lim.allow("k", now=0)[0] and lim.allow("k", now=0)[0]
    ok, wait = lim.allow("k", now=0)
    assert not ok and wait == pytest.approx(1.0)
    assert lim.allow("k", now=1.0)[0]


def _flaky(errors: list[Exception]) -> tuple[clients.Upstream, list[int]]:
    calls: list[int] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        if errors:
            raise errors.pop(0)
        return httpx.Response(200, json={"ok": True})

    up = clients.Upstream("test", "UNUSED_URL_VAR", "http://svc")
    up._client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://svc")
    return up, calls


def test_post_is_retried_when_it_was_never_sent() -> None:
    up, calls = _flaky([httpx.ConnectError("refused")])
    assert up.json("POST", "/users", json={}) == {"ok": True}
    assert len(calls) == 2


def test_post_that_reached_its_handler_is_not_replayed() -> None:
    """Regression (review on #27): the upstream runs the handler (creates the user), then the
    connection breaks before a valid response. Replaying the POST would create a duplicate."""
    from fastapi import HTTPException

    created: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        created.append(req.content.decode())  # side effect happens on the server
        raise httpx.RemoteProtocolError("server disconnected without sending a response")

    up = clients.Upstream("test", "UNUSED_URL_VAR", "http://svc")
    up._client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://svc")
    with pytest.raises(HTTPException) as e:
        up.json("POST", "/users", json={"email": "a@example.com"})
    assert e.value.status_code == 503
    assert len(created) == 1


@pytest.mark.parametrize(("method", "calls_expected"), [("GET", 2), ("PUT", 1), ("POST", 1)])
def test_ambiguous_failure_retried_only_for_read_only_methods(
    method: str, calls_expected: int
) -> None:
    up, calls = _flaky([httpx.RemoteProtocolError("connection closed")])
    try:
        up.json(method, "/x", json={} if method != "GET" else None)
    except Exception:
        pass
    assert len(calls) == calls_expected


def test_second_connection_failure_gives_503() -> None:
    from fastapi import HTTPException

    up, calls = _flaky([httpx.ConnectError("refused"), httpx.ConnectError("refused")])
    with pytest.raises(HTTPException) as e:
        up.json("GET", "/x")
    assert e.value.status_code == 503 and len(calls) == 2


def test_read_timeout_is_not_retried() -> None:
    from fastapi import HTTPException

    up, calls = _flaky([httpx.ReadTimeout("slow")])
    with pytest.raises(HTTPException):
        up.json("POST", "/users", json={})
    assert len(calls) == 1


def test_evidence_lookup_validates_and_proxies_to_kb(env: Any) -> None:
    tc, _, _ = env
    asked: list[str] = []

    def kb(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.params["ids"])
        item = {
            "evidence_id": "card_8f21#c2",
            "card_id": "card_8f21",
            "quote": "Export is slow",
            "source": "hackernews",
            "url": "https://news.ycombinator.com/item?id=1",
            "retrieved_at": T,
        }
        return httpx.Response(200, json=[item])

    clients.kb._client = httpx.Client(transport=httpx.MockTransport(kb), base_url="http://kb")
    try:
        h = _login(tc)
        assert tc.get("/evidence?ids=card_8f21%23c2").status_code == 401
        r = tc.get("/evidence", params={"ids": "card_8f21#c2,card_missing#c0"}, headers=h)
        assert r.status_code == 200 and r.json()[0]["quote"] == "Export is slow"
        assert asked == ["card_8f21#c2,card_missing#c0"]
        assert tc.get("/evidence", params={"ids": "../etc/passwd"}, headers=h).status_code == 422
        too_many = ",".join(f"card_a#c{i}" for i in range(51))
        assert tc.get("/evidence", params={"ids": too_many}, headers=h).status_code == 422
    finally:
        clients.kb._client = None


def test_sse_streams_agent_steps_from_the_trace(env: Any) -> None:
    tc, _, _ = env
    h = _login(tc)
    tc.put("/profile", json=PROFILE, headers=h)
    tc.post("/validate", json={"title": "Mine", "description": "my private idea text"}, headers=h)
    recs = [
        {
            "run_id": "run_1",
            "step_id": 1,
            "agent": "orchestrator",
            "kind": "decision",
            "tool": "state",
            "output": "assess",
            "ts": T,
        },
        {
            "run_id": "run_1",
            "step_id": 2,
            "agent": "demand_scorer",
            "kind": "llm_call",
            "tool": "score",
            "output": "score 3.5",
            "tokens_in": 100,
            "tokens_out": 20,
            "cost_usd": 0.002,
            "ts": T,
        },
    ]
    clients.agentops._client = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={
                    "run_id": "run_1",
                    "records": recs,
                    "total_cost_usd": 0.002,
                    "total_latency_ms": 0,
                },
            )
        ),
        base_url="http://m13",
    )
    token = h["Authorization"].split()[1]
    with tc.stream("GET", f"/runs/run_1/events?access_token={token}") as r:
        text = "".join(r.iter_text())
    kinds = [line.split(": ", 1)[1] for line in text.splitlines() if line.startswith("event: ")]
    assert kinds == [
        "run_started",
        "decision",
        "agent_started",
        "llm_call",
        "verdict",
        "run_finished",
    ]
    llm = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")][3]
    assert llm["agent"] == "demand_scorer" and llm["spent_usd"] == 0.002
    assert "120 tokens" in llm["message"]


def _ready_user(tc: TestClient, email: str = "a@example.com") -> dict[str, str]:
    h = _login(tc, email)
    tc.put("/profile", json=PROFILE, headers=h)
    return h


def test_discover_starts_a_discover_run_with_a_capped_count(env: Any) -> None:
    tc, m2, started = env
    h = _ready_user(tc)
    r = tc.post("/discover", json={"niche": "edtech", "count": 10}, headers=h)
    assert r.status_code == 202
    assert started[0]["kind"] == "discover" and started[0]["count"] == 3
    assert started[0]["user_id"] == "u_1" and started[0]["niche"] == "edtech"
    assert m2.runs[r.json()["run_id"]]["kind"] == "discover"


def test_answer_and_approve_are_owner_only_proxies(env: Any) -> None:
    tc, _, started = env
    h = _ready_user(tc)
    rid = tc.post(
        "/validate", json={"title": "Mine", "description": "my private idea"}, headers=h
    ).json()["run_id"]
    assert (
        tc.post(
            f"/runs/{rid}/answer", json={"question_id": "q", "answer": "20"}, headers=h
        ).status_code
        == 200
    )
    assert started[-1]["_path"].endswith("/answer")
    other = _ready_user(tc, "b@example.com")
    assert (
        tc.post(
            f"/runs/{rid}/approve", json={"approval_id": "ap", "approve": True}, headers=other
        ).status_code
        == 404
    )


def test_whatif_applies_a_suggestion_as_a_new_version(env: Any) -> None:
    tc, m2, started = env
    h = _ready_user(tc)
    tc.post("/validate", json={"title": "Lecture cards", "description": "flashcards"}, headers=h)
    r = tc.post("/ideas/idea_1/whatif", json={"version": 1, "suggestion_index": 0}, headers=h)
    assert r.status_code == 202
    v2 = m2.versions["idea_1"][1]
    assert v2["version"] == 2 and "Raise competition" in v2["text"]
    assert v2["change_note"].startswith("what-if on v1")
    assert started[-1]["version"] == 2 and started[-1]["kind"] == "validate"
    bad = tc.post("/ideas/idea_1/whatif", json={"version": 1, "suggestion_index": 9}, headers=h)
    assert bad.status_code == 422


def test_challenge_goes_to_the_orchestrator(env: Any) -> None:
    tc, _, started = env
    h = _ready_user(tc)
    tc.post("/validate", json={"title": "Lecture cards", "description": "flashcards"}, headers=h)
    r = tc.post(
        "/ideas/idea_1/challenge",
        json={"version": 1, "dimension": "demand_pain", "claim": "x"},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["outcome"] == "removed"
    assert started[-1]["_path"] == "/challenge" and started[-1]["dimension"] == "demand_pain"


def test_compare_two_versions_on_all_six_dimensions(env: Any) -> None:
    tc, _, _ = env
    h = _ready_user(tc)
    tc.post("/validate", json={"title": "Lecture cards", "description": "flashcards"}, headers=h)
    tc.post(
        "/ideas/idea_1/whatif",
        json={"version": 1, "custom_change": "narrow to one course"},
        headers=h,
    )
    r = tc.get("/compare", params={"a": "idea_1:1", "b": "idea_1:2"}, headers=h)
    assert r.status_code == 200
    body = r.json()
    assert [row["dimension"] for row in body["rows"]] == [
        "demand_pain",
        "competition",
        "differentiation",
        "feasibility",
        "risk",
        "learning",
    ]
    assert body["a"]["version"] == 1 and body["b"]["version"] == 2
    assert tc.get("/compare", params={"a": "idea_1", "b": "idea_1:2"}, headers=h).status_code == 422
