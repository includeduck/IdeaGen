from __future__ import annotations

import asyncio
import html
import json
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
            "https://hacker-news.firebaseio.com/v0/showstories.json": "[101]",
            "https://hacker-news.firebaseio.com/v0/askstories.json": "[102]",
            "https://hacker-news.firebaseio.com/v0/item/101.json": (
                '{"type":"story","title":"Public project","text":"User problem","time":1790000000}'
            ),
            "https://hacker-news.firebaseio.com/v0/item/102.json": (
                '{"type":"story","title":"Ask HN: How do you handle this?","text":"","kids":[201]}'
            ),
            "https://hacker-news.firebaseio.com/v0/item/201.json": (
                '{"type":"comment","text":"I spend hours doing this manually."}'
            ),
        }
    )

    result = asyncio.run(HackerNewsScout(m5).collect(limit=3))

    assert len(result.cards) == 2
    assert result.cards[0].name == "Public project"
    assert result.cards[0].source == Source.HACKERNEWS
    assert "I spend hours doing this manually." in result.cards[1].text
    assert [url for _, url in m5.calls] == [
        "https://hacker-news.firebaseio.com/v0/showstories.json",
        "https://hacker-news.firebaseio.com/v0/askstories.json",
        "https://hacker-news.firebaseio.com/v0/item/101.json",
        "https://hacker-news.firebaseio.com/v0/item/102.json",
        "https://hacker-news.firebaseio.com/v0/item/201.json",
    ]


def test_github_scout_maps_api_items_to_idea_cards() -> None:
    url = "https://api.github.com/search/repositories?q=startup+idea&sort=stars&order=desc&per_page=1&page=1"
    m5 = FixtureM5(
        {
            url: (
                '{"items":[{"full_name":"team/project","description":"A public tool",'
                '"html_url":"https://github.com/team/project","stargazers_count":42,'
                '"language":"Python","created_at":"2024-01-02T00:00:00Z"}]}'
            )
        }
    )

    result = asyncio.run(GitHubScout(m5).collect(limit=1))

    assert len(result.cards) == 1
    assert result.cards[0].name == "team/project"
    assert str(result.cards[0].url) == "https://github.com/team/project"
    assert result.cards[0].published_at.isoformat() == "2024-01-02"
    assert result.cards[0].source == Source.GITHUB
    assert len(m5.calls) == 1
    assert m5.calls[0][0] == Source.GITHUB


def test_github_scout_pages_past_the_first_hundred_results() -> None:
    base = "https://api.github.com/search/repositories?q=startup+idea&sort=stars&order=desc&"
    first_page = [
        {"full_name": f"team/project-{index}", "description": f"Tool {index}"}
        for index in range(100)
    ]
    second_page = [{"full_name": "team/project-100", "description": "Last tool"}]
    first_url = base + "per_page=100&page=1"
    second_url = base + "per_page=1&page=2"
    m5 = FixtureM5(
        {
            first_url: json.dumps({"items": first_page}),
            second_url: json.dumps({"items": second_page}),
        }
    )

    result = asyncio.run(GitHubScout(m5).collect(limit=101))

    assert len(result.cards) == 101
    assert [url for _, url in m5.calls] == [first_url, second_url]


def test_yc_scout_fetches_sitemap_and_parses_company_data_page_via_m5() -> None:
    alpha = json.dumps(
        {
            "props": {
                "company": {
                    "name": "Alpha Labs",
                    "one_liner": "Automates research",
                    "long_description": "Full details.",
                    "tags": ["ai", "research"],
                    "batch_name": "W24",
                    "website": "https://alpha.example",
                }
            }
        }
    )
    m5 = FixtureM5(
        {
            "https://www.ycombinator.com/companies/sitemap": (
                "<urlset><url><loc>https://www.ycombinator.com/companies/alpha</loc></url></urlset>"
            ),
            "https://www.ycombinator.com/companies/alpha": (
                f"<div data-page='{html.escape(alpha, quote=True)}'></div>"
            ),
        }
    )

    result = asyncio.run(YCombinatorScout(m5).collect(limit=1))

    assert [card.name for card in result.cards] == ["Alpha Labs"]
    assert result.cards[0].summary == "Automates research"
    assert "Full details." in result.cards[0].text
    assert "W24" in result.cards[0].niche_tags
    assert [url for _, url in m5.calls] == [
        "https://www.ycombinator.com/companies/sitemap",
        "https://www.ycombinator.com/companies/alpha",
    ]


def test_yc_scout_skips_nested_sitemap_category_urls() -> None:
    alpha = json.dumps({"props": {"company": {"name": "Alpha"}}})
    m5 = FixtureM5(
        {
            "https://www.ycombinator.com/companies/sitemap": (
                "<urlset>"
                "<url><loc>https://www.ycombinator.com/companies/industry/ai</loc></url>"
                "<url><loc>https://www.ycombinator.com/companies/alpha</loc></url>"
                "</urlset>"
            ),
            "https://www.ycombinator.com/companies/alpha": (
                f"<div data-page='{html.escape(alpha, quote=True)}'></div>"
            ),
        }
    )

    result = asyncio.run(YCombinatorScout(m5).collect(limit=1))

    assert [card.name for card in result.cards] == ["Alpha"]
    assert [url for _, url in m5.calls] == [
        "https://www.ycombinator.com/companies/sitemap",
        "https://www.ycombinator.com/companies/alpha",
    ]


def test_source_failure_is_reported_without_raising() -> None:
    m5 = FixtureM5(
        {"https://hacker-news.firebaseio.com/v0/showstories.json": FetchBlockReason.UPSTREAM_ERROR}
    )
    result = asyncio.run(HackerNewsScout(m5).collect())
    assert result.cards == []
    assert result.errors == ["story feeds: upstream_error"]


def test_empty_official_story_feeds_return_no_cards_without_error() -> None:
    m5 = FixtureM5(
        {
            "https://hacker-news.firebaseio.com/v0/showstories.json": "[]",
            "https://hacker-news.firebaseio.com/v0/askstories.json": "[]",
        }
    )

    result = asyncio.run(HackerNewsScout(m5).collect())

    assert result.cards == []
    assert result.errors == []
    assert len(m5.calls) == 2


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
