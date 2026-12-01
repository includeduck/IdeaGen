"""Fixture-friendly official-source adapters; all outbound requests go via M5."""

from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from urllib.parse import quote, urlencode

from idea_schemas import IdeaCard, Source
from idea_schemas.api.internal import FetchResponse

from .client import M5Client

HN_API = "https://hacker-news.firebaseio.com/v0"
GITHUB_API = "https://api.github.com"
YC_SITEMAP = "https://www.ycombinator.com/companies/sitemap"
GITHUB_QUERIES = (
    "startup idea",
    "entrepreneurship tool",
    "marketplace startup",
    "workflow automation SaaS",
    "student problem app",
    "open source SaaS",
)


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
            story_ids: list[int] = []
            for feed in ("showstories", "askstories"):
                response = await self._m5.fetch_text(self.source, f"{HN_API}/{feed}.json")
                feed_ids = json.loads(response.text)
                if not isinstance(feed_ids, list):
                    raise ValueError(f"{feed} response must be a list")
                story_ids.extend(
                    story_id
                    for story_id in feed_ids
                    if isinstance(story_id, int) and story_id not in story_ids
                )
        except Exception as exc:  # a source outage is reported, not hidden
            result.errors.append(f"story feeds: {exc}")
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
                comments: list[str] = []
                if title.lower().startswith("ask hn"):
                    for comment_id in (story.get("kids") or [])[:3]:
                        try:
                            comment = await self._m5.fetch_text(
                                self.source, f"{HN_API}/item/{int(comment_id)}.json"
                            )
                            comment_item = json.loads(comment.text)
                            if (
                                isinstance(comment_item, dict)
                                and comment_item.get("type") == "comment"
                                and not comment_item.get("deleted")
                                and not comment_item.get("dead")
                            ):
                                comment_text = str(comment_item.get("text") or "")
                                comments.append(
                                    html.unescape(re.sub(r"<[^>]+>", " ", comment_text))
                                )
                        except Exception as exc:
                            result.errors.append(f"comment {comment_id}: {exc}")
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
                        summary=(body + " " + " ".join(comments))[:500],
                        text="\n".join([title, body, *comments]).strip(),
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
        seen: set[str] = set()
        queries = (query, *(term for term in GITHUB_QUERIES if term != query))
        for search_query in queries:
            page = 1
            while len(result.cards) < limit and page <= 10:
                per_page = min(100, limit - len(result.cards))
                params = urlencode(
                    {
                        "q": search_query,
                        "sort": "stars",
                        "order": "desc",
                        "per_page": per_page,
                        "page": page,
                    }
                )
                url = f"{GITHUB_API}/search/repositories?{params}"
                try:
                    response = await self._m5.fetch_text(self.source, url)
                    payload = json.loads(response.text)
                    items = payload.get("items") if isinstance(payload, dict) else None
                    if not isinstance(items, list):
                        raise ValueError("repository search response has no items list")
                except Exception as exc:
                    result.errors.append(f"repository search ({search_query}, page {page}): {exc}")
                    break
                if not items:
                    break
                for item in items:
                    try:
                        full_name = str(item["full_name"])
                        if full_name in seen:
                            continue
                        seen.add(full_name)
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
                                tags=[
                                    "github",
                                    *([str(item["language"])] if item.get("language") else []),
                                ],
                            )
                        )
                        if len(result.cards) >= limit:
                            break
                    except Exception as exc:
                        result.errors.append(f"repository item: {exc}")
                if len(items) < per_page:
                    break
                page += 1
        return result


class _CompanySitemap(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_loc = False
        self.items: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "loc":
            self._in_loc = True
        elif tag == "a":
            href = dict(attrs).get("href")
            if href and "/companies/" in href:
                self.items.append(href)

    def handle_data(self, data: str) -> None:
        if self._in_loc:
            self.items.append(data.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag == "loc":
            self._in_loc = False


class _CompanyPage(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.company: dict[str, object] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data_page = dict(attrs).get("data-page")
        if not data_page:
            return
        try:
            page = json.loads(html.unescape(data_page))
            company = page.get("props", {}).get("company")
            if isinstance(company, dict):
                self.company = company
        except (AttributeError, TypeError, json.JSONDecodeError):
            return


class YCombinatorScout:
    source = Source.YC

    def __init__(self, m5: M5Client) -> None:
        self._m5 = m5

    async def collect(self, *, limit: int = 10) -> ScoutResult:
        result = ScoutResult(self.source)
        try:
            response: FetchResponse = await self._m5.fetch_text(self.source, YC_SITEMAP)
            parser = _CompanySitemap()
            parser.feed(response.text)
        except Exception as exc:
            result.errors.append(f"company sitemap: {exc}")
            return result

        seen: set[str] = set()
        for item_url in parser.items:
            match = re.search(
                r"https?://www\.ycombinator\.com/companies/[A-Za-z0-9-]+|/companies/[A-Za-z0-9-]+",
                item_url,
            )
            if not match:
                continue
            path = match.group(0)
            if path.startswith("https://www.ycombinator.com"):
                canonical_url = path
                path = path.removeprefix("https://www.ycombinator.com")
            else:
                canonical_url = f"https://www.ycombinator.com{path}"
            if path == "/companies/sitemap" or path in seen:
                continue
            seen.add(path)
            try:
                page_response = await self._m5.fetch_text(self.source, canonical_url)
                page_parser = _CompanyPage()
                page_parser.feed(page_response.text)
                company = page_parser.company
                if company is None:
                    result.errors.append(f"company page had no data-page company: {canonical_url}")
                    continue
                name = str(company.get("name") or path.rsplit("/", 1)[-1])
                one_liner = str(company.get("one_liner") or "")
                description = str(company.get("long_description") or "")
                raw_tags = company.get("tags")
                tags = [str(tag) for tag in raw_tags] if isinstance(raw_tags, list) else []
                batch = str(company.get("batch_name") or "")
                website = str(company.get("website") or "")
                details = [
                    one_liner,
                    description,
                    f"Batch: {batch}" if batch else "",
                    f"Website: {website}" if website else "",
                ]
                result.cards.append(
                    _card(
                        source=self.source,
                        url=canonical_url,
                        name=name,
                        summary=one_liner,
                        text="\n".join(value for value in details if value),
                        fetched_at=page_response.fetched_at,
                        tags=["yc", *tags, *([batch] if batch else [])],
                    )
                )
                if len(result.cards) >= limit:
                    break
            except Exception as exc:
                result.errors.append(f"company page {canonical_url}: {exc}")
        if not result.cards:
            result.errors.append("company sitemap contained no parsable company pages")
        return result
