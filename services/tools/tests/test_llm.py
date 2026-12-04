"""M5 hosted-model proxy: fallback order, empty/429 handling, no key, host allow-list."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from idea_schemas.api.internal import LLMRequest

from services.tools.src import llm


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOSTED_MODEL_API_KEY", "test-key")
    monkeypatch.setenv("HOSTED_MODEL_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("HOSTED_MODEL_NAME", "m/primary:free")
    monkeypatch.setenv("HOSTED_MODEL_FALLBACKS", "m/second:free,m/third:free")
    monkeypatch.setenv("HOSTED_MODEL_MAX_TOKENS", "2000")


REQ = LLMRequest(messages=[{"role": "user", "content": "hi"}])


def proxy(replies: dict[str, httpx.Response], seen: list[dict]) -> llm.LLMProxy:
    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append({"model": body["model"], "auth": req.headers["authorization"], **body})
        return replies[body["model"]]

    async def no_wait(_: float) -> None:
        return None

    return llm.LLMProxy(transport=httpx.MockTransport(handler), sleep=no_wait)


def ok(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
    )


def test_falls_back_past_rate_limit_and_empty_reply() -> None:
    seen: list[dict] = []
    p = proxy(
        {
            "m/primary:free": httpx.Response(429),
            "m/second:free": ok("   "),
            "m/third:free": ok('{"score": 3}'),
        },
        seen,
    )
    r = asyncio.run(p.chat(REQ))
    assert r.ok and r.model == "m/third:free" and r.content == '{"score": 3}'
    assert [a.status for a in r.attempts] == ["rate_limited", "empty", "ok"]
    assert r.tokens_in == 10 and r.tokens_out == 5
    assert seen[0]["auth"] == "Bearer test-key" and seen[0]["max_tokens"] == 2000
    assert seen[0]["response_format"] == {"type": "json_object"}


def test_all_fail_returns_not_ok_with_every_attempt() -> None:
    p = proxy(
        {m: httpx.Response(503) for m in ("m/primary:free", "m/second:free", "m/third:free")}, []
    )
    r = asyncio.run(p.chat(REQ))
    assert not r.ok and [a.status for a in r.attempts] == ["http_503"] * 3


def test_no_key_never_calls_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HOSTED_MODEL_API_KEY")
    seen: list[dict] = []
    r = asyncio.run(proxy({}, seen).chat(REQ))
    assert not r.ok and r.attempts[0].status == "no_key" and seen == []


def test_only_allow_listed_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOSTED_MODEL_BASE_URL", "https://evil.example.com/v1")
    with pytest.raises(ValueError):
        llm.LLMProxy()


def test_google_ai_studio_is_allowed_and_called_like_openrouter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "HOSTED_MODEL_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai"
    )
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": 1}'}}], "usage": {}},
        )

    async def no_wait(_: float) -> None:
        return None

    p = llm.LLMProxy(transport=httpx.MockTransport(handler), sleep=no_wait)
    r = asyncio.run(p.chat(REQ))
    assert r.ok and r.content == '{"ok": 1}' and r.cost_usd == 0.0
    assert (
        str(seen[0].url)
        == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )
    assert seen[0].headers["authorization"].startswith("Bearer ")


def test_all_rate_limited_waits_once_then_retries_the_chain() -> None:
    seen: list[dict] = []
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        body = json.loads(req.content)
        seen.append(body["model"])
        return ok('{"x": 1}') if calls["n"] > 3 else httpx.Response(429)

    waited: list[float] = []

    async def fake_sleep(s: float) -> None:
        waited.append(s)

    p = llm.LLMProxy(transport=httpx.MockTransport(handler), sleep=fake_sleep)
    r = asyncio.run(p.chat(REQ))
    assert r.ok and r.model == "m/primary:free"
    assert seen == ["m/primary:free", "m/second:free", "m/third:free", "m/primary:free"]
    assert waited.count(llm.RETRY_AFTER_S) == 1  # plus pacing waits between sends


def test_sends_are_spaced_to_respect_the_free_tier_rate() -> None:
    waited: list[float] = []

    async def fake_sleep(s: float) -> None:
        waited.append(s)

    p = llm.LLMProxy(transport=httpx.MockTransport(lambda r: ok('{"x": 1}')), sleep=fake_sleep)

    async def two() -> None:
        await p.chat(REQ)
        await p.chat(REQ)

    asyncio.run(two())
    assert len(waited) == 1 and 0 < waited[0] <= llm.MIN_INTERVAL_S + 1e-6  # float clock noise


def test_excluded_models_are_skipped() -> None:
    seen: list[dict] = []
    p = proxy({"m/second:free": ok('{"x": 2}')}, seen)
    r = asyncio.run(p.chat(REQ.model_copy(update={"exclude_models": ["m/primary:free"]})))
    assert r.ok and r.model == "m/second:free" and [s["model"] for s in seen] == ["m/second:free"]
    every = ["m/primary:free", "m/second:free", "m/third:free"]
    r = asyncio.run(proxy({}, seen).chat(REQ.model_copy(update={"exclude_models": every})))
    assert not r.ok and r.attempts[0].status == "all_excluded"
