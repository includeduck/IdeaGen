from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
from idea_schemas import Source
from idea_schemas.api.internal import FetchBlockReason, FetchRequest

from services.tools.src.fetch import FetchService


def call(handler, request: FetchRequest, **options):
    async def run():
        options.setdefault("sleep", asyncio.sleep)
        options.setdefault("minimum_intervals", {source: 0 for source in Source})
        service = FetchService(
            transport=httpx.MockTransport(handler),
            **options,
        )
        try:
            return await service.fetch(request)
        finally:
            await service.aclose()

    return asyncio.run(run())


def allow_robots(url: str) -> httpx.Response:
    return httpx.Response(200, text="User-agent: *\nAllow: /\n")


def test_rejects_unlisted_host_and_non_https_without_network_call() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        return httpx.Response(200)

    blocked = call(
        handler,
        FetchRequest(url="https://example.com/items", source=Source.GITHUB),
    )
    insecure = call(
        handler,
        FetchRequest(url="http://api.github.com/repos/a/b", source=Source.GITHUB),
    )
    assert blocked.blocked == FetchBlockReason.DOMAIN_NOT_ALLOWED
    assert insecure.blocked == FetchBlockReason.DOMAIN_NOT_ALLOWED
    assert calls == []


def test_unsupported_source_is_blocked_instead_of_crashing() -> None:
    result = call(
        lambda request: httpx.Response(200),
        FetchRequest(url="https://api.github.com/repos/example/repo", source=Source.REDDIT),
    )
    assert result.blocked == FetchBlockReason.DOMAIN_NOT_ALLOWED


def test_robots_gate_and_response_cache() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return allow_robots(str(request.url))
        assert request.headers["user-agent"] == "IdeaGen/1.0 (research evidence scout)"
        return httpx.Response(
            200, json={"name": "repo"}, headers={"content-type": "application/json"}
        )

    async def run():
        service = FetchService(
            transport=httpx.MockTransport(handler),
            minimum_intervals={source: 0 for source in Source},
        )
        request = FetchRequest(
            url="https://api.github.com/repos/example/repo", source=Source.GITHUB
        )
        try:
            first = await service.fetch(request)
            second = await service.fetch(request)
            return first, second
        finally:
            await service.aclose()

    first, second = asyncio.run(run())
    assert first.ok is True
    assert first.blocked is None
    assert first.from_cache is False
    assert second.from_cache is True
    assert calls.count("https://api.github.com/robots.txt") == 1
    assert calls.count("https://api.github.com/repos/example/repo") == 1


def test_robots_disallow_blocks_data_request() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, text="User-agent: *\nDisallow: /repos/private\n")

    result = call(
        handler,
        FetchRequest(url="https://api.github.com/repos/private/repo", source=Source.GITHUB),
    )
    assert result.blocked == FetchBlockReason.ROBOTS_DISALLOWED
    assert calls == ["/robots.txt"]


def test_404_robots_file_allows_official_api_request() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, json=["story"])

    result = call(
        handler,
        FetchRequest(
            url="https://hacker-news.firebaseio.com/v0/topstories.json", source=Source.HACKERNEWS
        ),
    )
    assert result.ok is True
    assert result.blocked is None
    assert calls == ["/robots.txt", "/v0/topstories.json"]


def test_robots_wildcards_allow_hn_json_but_disallow_root() -> None:
    robots_txt = """User-agent: *
Allow: /*.json$
Allow: /*.json?*$
Disallow: /
"""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots_txt)
        return httpx.Response(200, json=[123])

    allowed = call(
        handler,
        FetchRequest(
            url="https://hacker-news.firebaseio.com/v0/topstories.json", source=Source.HACKERNEWS
        ),
    )
    denied = call(
        handler,
        FetchRequest(url="https://hacker-news.firebaseio.com/v0/", source=Source.HACKERNEWS),
    )

    assert allowed.ok is True
    assert allowed.blocked is None
    assert denied.blocked == FetchBlockReason.ROBOTS_DISALLOWED
    assert calls == ["/robots.txt", "/v0/topstories.json", "/robots.txt"]


def test_yc_sitemap_accepts_xml_response_type() -> None:
    seen_accept: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        seen_accept.append(request.headers["accept"])
        return httpx.Response(
            200,
            text="<urlset><url><loc>/companies/alpha</loc></url></urlset>",
            headers={"content-type": "application/xml"},
        )

    result = call(
        handler,
        FetchRequest(url="https://www.ycombinator.com/companies/sitemap", source=Source.YC),
    )
    assert result.ok is True
    assert result.content_type == "application/xml"
    assert "*/*" in seen_accept[0]


def test_retries_429_using_retry_after_and_returns_contract_error() -> None:
    statuses = iter((429, 200))
    sleeps: list[float] = []

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return allow_robots(str(request.url))
        status = next(statuses)
        if status == 429:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"items": []})

    result = call(
        handler,
        FetchRequest(url="https://api.github.com/search/repositories?q=idea", source=Source.GITHUB),
        sleep=sleep,
    )
    assert result.ok is True
    assert 0.0 in sleeps


def test_long_retry_after_is_reported_without_unbounded_sleep() -> None:
    sleeps: list[float] = []

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return allow_robots(str(request.url))
        return httpx.Response(429, headers={"Retry-After": "3600"})

    result = call(
        handler,
        FetchRequest(url="https://api.github.com/repos/example/repo", source=Source.GITHUB),
        sleep=sleep,
    )
    assert result.blocked == FetchBlockReason.RATE_LIMITED
    assert result.retry_after_s == 3600
    assert sleeps == []


def test_github_token_and_scout_user_agent_are_applied(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "fixture-token")
    monkeypatch.setenv("SCOUT_USER_AGENT", "IdeaGenTest/1.0 (test scout)")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/robots.txt":
            return allow_robots(str(request.url))
        return httpx.Response(200, json={"name": "repo"})

    result = call(
        handler,
        FetchRequest(url="https://api.github.com/repos/example/repo", source=Source.GITHUB),
    )
    assert result.ok
    assert all(request.headers["user-agent"] == "IdeaGenTest/1.0 (test scout)" for request in seen)
    assert all(request.headers["authorization"] == "Bearer fixture-token" for request in seen)


def test_exhausted_server_errors_return_upstream_error_and_retry_hint() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return allow_robots(str(request.url))
        return httpx.Response(503)

    result = call(
        handler,
        FetchRequest(
            url="https://hacker-news.firebaseio.com/v0/item/1.json", source=Source.HACKERNEWS
        ),
        max_retries=1,
        backoff_base_s=0.25,
    )
    assert result.ok is False
    assert result.blocked == FetchBlockReason.UPSTREAM_ERROR
    assert result.retry_after_s == 0.5


def test_rejects_oversized_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return allow_robots(str(request.url))
        return httpx.Response(200, content=b"x" * 30)

    result = call(
        handler,
        FetchRequest(
            url="https://hacker-news.firebaseio.com/v0/item/1.json",
            source=Source.HACKERNEWS,
            max_bytes=20,
        ),
    )
    assert result.blocked == FetchBlockReason.TOO_LARGE


def test_timeout_is_returned_as_contract_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("fixture timeout", request=request)

    result = call(
        handler,
        FetchRequest(url="https://api.github.com/repos/example/repo", source=Source.GITHUB),
        max_retries=0,
    )
    assert result.blocked == FetchBlockReason.TIMEOUT


def test_does_not_follow_external_redirects() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return allow_robots(str(request.url))
        return httpx.Response(302, headers={"Location": "https://example.com/"})

    result = call(
        handler,
        FetchRequest(url="https://api.github.com/repos/example/repo", source=Source.GITHUB),
    )
    assert result.ok is False
    assert result.blocked == FetchBlockReason.UPSTREAM_ERROR


def test_sanitizes_poisoned_page_fixtures_and_preserves_benign_text() -> None:
    fixtures = json.loads(
        (Path(__file__).parent / "fixtures" / "poisoned_pages.json").read_text(encoding="utf-8")
    )
    for fixture in fixtures:
        result = call(
            lambda request, body=fixture["input"]: (
                allow_robots(str(request.url))
                if request.url.path == "/robots.txt"
                else httpx.Response(200, text=body)
            ),
            FetchRequest(url="https://api.github.com/repos/example/repo", source=Source.GITHUB),
        )
        assert result.text == fixture["expected"], fixture["name"]
        assert result.removed_instructions == (
            0 if fixture["name"] == "benign policy discussion" else 1
        )
