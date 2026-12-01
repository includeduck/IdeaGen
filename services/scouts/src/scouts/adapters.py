"""Fixture-friendly official-source adapters; all outbound requests go via M5."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from urllib.parse import quote, urlencode

from idea_schemas import IdeaCard, Source
from idea_schemas.api.internal import FetchResponse

from .client import M5Client

HN_API = "https://hacker-news.firebaseio.com/v0"
GITHUB_API = "https://api.github.com"
YC_DIRECTORY = "https://www.ycombinator.com/companies"


@dataclass
class ScoutResult:
    source: Source
    cards: list[IdeaCard] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _card_id(url: str) -> str:
    return "card_" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def _card(
    *,
    source: Source,
    url: str,
    name: str,
    summary: str,
    text: str,
    fetched_at: datetime,
    published_at: date | None = None,
    tags: list[str] | None = None,
) -> IdeaCard:
    return IdeaCard(
        id=_card_id(url),
        name=name[:200] or "Untitled public project",
        summary=summary[:500],
        problem="",
        customer="",
        niche_tags=tags or [],
        stage="unknown",
        funding_usd=None,
        source=source,
        url=url,
        published_at=published_at,
        fetched_at=fetched_at,
        text=text,
    )


class HackerNewsScout:
    source = Source.HACKERNEWS

    def __init__(self, m5: M5Client) -> None:
        self._m5 = m5

    async def collect(self, *, limit: int = 10) -> ScoutResult:
        result = ScoutResult(self.source)
        try:
            response = await self._m5.fetch_text(self.source, f"{HN_API}/topstories.json")
            story_ids = json.loads(response.text)
            if not isinstance(story_ids, list):
                raise ValueError("top stories response must be a list")
        except Exception as exc:  # a source outage is reported, not hidden
            result.errors.append(f"topstories: {exc}")
            return result

        for story_id in story_ids[:limit]:
            try:
                item = await self._m5.fetch_text(self.source, f"{HN_API}/item/{int(story_id)}.json")
                story = json.loads(item.text)
                if not isinstance(story, dict) or story.get("type") != "story":
                    continue
                if story.get("deleted") or story.get("dead"):
                    continue
                link = f"https://news.ycombinator.com/item?id={int(story_id)}"
                title = str(story.get("title") or "Untitled Hacker News story")
                body = str(story.get("text") or "")
                posted = (
                    datetime.fromtimestamp(int(story["time"]), UTC).date()
                    if story.get("time")
                    else None
                )
                result.cards.append(
                    _card(
                        source=self.source,
                        url=link,
                        name=title,
                        summary=body,
                        text=(title + "\n" + body).strip(),
                        fetched_at=item.fetched_at,
                        published_at=posted,
                        tags=["hacker-news"],
                    )
                )
            except Exception as exc:
                result.errors.append(f"story {story_id}: {exc}")
        return result


class GitHubScout:
    source = Source.GITHUB

    def __init__(self, m5: M5Client) -> None:
        self._m5 = m5

    async def collect(self, *, limit: int = 10, query: str = "startup idea") -> ScoutResult:
        result = ScoutResult(self.source)
        params = urlencode(
            {"q": query, "sort": "stars", "order": "desc", "per_page": min(limit, 100)}
        )
        url = f"{GITHUB_API}/search/repositories?{params}"
        try:
            response = await self._m5.fetch_text(self.source, url)
            payload = json.loads(response.text)
            items = payload.get("items") if isinstance(payload, dict) else None
            if not isinstance(items, list):
                raise ValueError("repository search response has no items list")
        except Exception as exc:
            result.errors.append(f"repository search: {exc}")
            return result

        for item in items[:limit]:
            try:
                full_name = str(item["full_name"])
                canonical_url = f"https://github.com/{quote(full_name, safe='/')}"
                description = str(item.get("description") or "")
                details = [f"Stars: {int(item.get('stargazers_count', 0))}"]
                if item.get("language"):
                    details.append(f"Language: {item['language']}")
                if item.get("created_at"):
                    details.append(f"Created: {item['created_at']}")
                result.cards.append(
                    _card(
                        source=self.source,
                        url=canonical_url,
                        name=full_name,
                        summary=description,
                        text="\n".join([full_name, description, *details]),
                        fetched_at=response.fetched_at,
                        published_at=(
                            date.fromisoformat(str(item["created_at"])[:10])
                            if item.get("created_at")
                            else None
                        ),
                        tags=["github", *([str(item["language"])] if item.get("language") else [])],
                    )
                )
            except Exception as exc:
                result.errors.append(f"repository item: {exc}")
        return result


class _CompanyLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._href: str | None = None
        self._text: list[str] = []
        self.items: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if href and href.startswith("/companies/"):
            self._href = href.split("?", 1)[0].rstrip("/")
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href:
            name = " ".join("".join(self._text).split())
            if name:
                self.items.append((self._href, name))
            self._href = None
            self._text = []


class YCombinatorScout:
    source = Source.YC

    def __init__(self, m5: M5Client) -> None:
        self._m5 = m5

    async def collect(self, *, limit: int = 10) -> ScoutResult:
        result = ScoutResult(self.source)
        try:
            response: FetchResponse = await self._m5.fetch_text(self.source, YC_DIRECTORY)
            parser = _CompanyLinks()
            parser.feed(response.text)
        except Exception as exc:
            result.errors.append(f"company directory: {exc}")
            return result

        seen: set[str] = set()
        for path, name in parser.items:
            if path in seen:
                continue
            seen.add(path)
            result.cards.append(
                _card(
                    source=self.source,
                    url=f"https://www.ycombinator.com{path}",
                    name=name,
                    summary="",
                    text=name,
                    fetched_at=response.fetched_at,
                    tags=["yc"],
                )
            )
            if len(result.cards) >= limit:
                break
        if not result.cards:
            result.errors.append("company directory contained no parsable company links")
        return result
