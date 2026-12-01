from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import httpx
from idea_schemas import Source
from idea_schemas.api.internal import FetchBlockReason, FetchResponse
from scouts.adapters import GitHubScout, HackerNewsScout, YCombinatorScout
from scouts.client import FetchError, M5Client

FETCHED_AT = datetime(2026, 12, 1, tzinfo=UTC)


class FixtureM5:
    def __init__(self, payloads: dict[str, str | FetchBlockReason]) -> None:
        self.payloads = payloads
        self.calls: list[tuple[Source, str]] = []

    async def fetch_text(self, source: Source, url: str) -> FetchResponse:
        self.calls.append((source, url))
        payload = self.payloads.get(url, "{}")
        if isinstance(payload, FetchBlockReason):
            response = FetchResponse(
                url=url,
                ok=False,
                blocked=payload,
                fetched_at=FETCHED_AT,
            )
            raise FetchError(response)
        return FetchResponse(
            url=url,
            ok=True,
            status_code=200,
            content_type="application/json",
            text=payload,
            fetched_at=FETCHED_AT,
        )


def test_hacker_news_uses_only_m5_and_records_partial_item_failure() -> None:
    m5 = FixtureM5(
        {
            "https://hacker-news.firebaseio.com/v0/topstories.json": "[101, 102]",
            "https://hacker-news.firebaseio.com/v0/item/101.json": (
                '{"type":"story","title":"Public project","text":"User problem","time":1790000000}'
            ),
            "https://hacker-news.firebaseio.com/v0/item/102.json": FetchBlockReason.TIMEOUT,
        }
    )

    result = asyncio.run(HackerNewsScout(m5).collect(limit=3))

    assert len(result.cards) == 1
    assert result.cards[0].name == "Public project"
    assert result.cards[0].source == Source.HACKERNEWS
    assert result.errors == ["story 102: timeout"]
    assert [url for _, url in m5.calls] == [
        "https://hacker-news.firebaseio.com/v0/topstories.json",
        "https://hacker-news.firebaseio.com/v0/item/101.json",
        "https://hacker-news.firebaseio.com/v0/item/102.json",
    ]


def test_github_scout_maps_api_items_to_idea_cards() -> None:
    url = (
        "https://api.github.com/search/repositories?q=startup+idea&sort=stars&order=desc&per_page=5"
    )
    m5 = FixtureM5(
        {
            url: (
                '{"items":[{"full_name":"team/project","description":"A public tool",'
                '"html_url":"https://github.com/team/project","stargazers_count":42,'
                '"language":"Python","created_at":"2024-01-02T00:00:00Z"}]}'
            )
        }
    )

    result = asyncio.run(GitHubScout(m5).collect(limit=5))

    assert len(result.cards) == 1
    assert result.cards[0].name == "team/project"
    assert str(result.cards[0].url) == "https://github.com/team/project"
    assert result.cards[0].published_at.isoformat() == "2024-01-02"
    assert result.cards[0].source == Source.GITHUB
    assert len(m5.calls) == 1
    assert m5.calls[0][0] == Source.GITHUB


def test_yc_scout_parses_unique_directory_links_from_m5_fixture() -> None:
    m5 = FixtureM5(
        {
            "https://www.ycombinator.com/companies": (
                '<a href="/companies/alpha">Alpha</a>'
                '<a href="/companies/alpha?from=home">Alpha repeated</a>'
                '<a href="/companies/beta">Beta Works</a>'
            )
        }
    )

    result = asyncio.run(YCombinatorScout(m5).collect(limit=5))

    assert [card.name for card in result.cards] == ["Alpha", "Beta Works"]
    assert [str(card.url) for card in result.cards] == [
        "https://www.ycombinator.com/companies/alpha",
        "https://www.ycombinator.com/companies/beta",
    ]
    assert len(m5.calls) == 1
    assert m5.calls[0][0] == Source.YC


def test_source_failure_is_reported_without_raising() -> None:
    m5 = FixtureM5(
        {"https://hacker-news.firebaseio.com/v0/topstories.json": FetchBlockReason.UPSTREAM_ERROR}
    )
    result = asyncio.run(HackerNewsScout(m5).collect())
    assert result.cards == []
    assert result.errors == ["topstories: upstream_error"]


def test_m5_client_posts_to_internal_fetch_api_only() -> None:
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "url": "https://api.github.com/repos/example/repo",
                "ok": True,
                "status_code": 200,
                "content_type": "application/json",
                "text": "{}",
                "from_cache": False,
                "removed_instructions": 0,
                "blocked": None,
                "retry_after_s": None,
                "fetched_at": "2026-12-01T00:00:00Z",
            },
        )

    client = httpx.AsyncClient(base_url="http://tools:8000", transport=httpx.MockTransport(handler))
    m5 = M5Client("http://tools:8000", client=client)

    async def fetch():
        try:
            return await m5.fetch_text(Source.GITHUB, "https://api.github.com/repos/example/repo")
        finally:
            await client.aclose()

    response = asyncio.run(fetch())
    assert response.ok is True
    assert len(requests) == 1
    assert str(requests[0].url) == "http://tools:8000/fetch"
    assert requests[0].method == "POST"
