"""M5 controlled fetch foundation using the frozen internal API contract."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from idea_schemas import Source
from idea_schemas.api.internal import FetchBlockReason, FetchRequest, FetchResponse

from .sanitize import sanitize_fetched_text

USER_AGENT = "IdeaGenBot/0.1"
MAX_ROBOTS_BYTES = 512_000
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class SourcePolicy:
    hosts: frozenset[str]
    path_prefixes: tuple[str, ...]
    minimum_interval_s: float


SOURCE_POLICIES: dict[Source, SourcePolicy] = {
    Source.HACKERNEWS: SourcePolicy(frozenset({"hacker-news.firebaseio.com"}), ("/v0/",), 0.1),
    Source.GITHUB: SourcePolicy(
        frozenset({"api.github.com"}), ("/search/repositories", "/repos/"), 1.0
    ),
    Source.YC: SourcePolicy(frozenset({"www.ycombinator.com"}), ("/companies",), 2.0),
}


@dataclass(frozen=True)
class _CachedResponse:
    expires_at: float
    response: FetchResponse


class FetchService:
    """Allow-listed HTTP client with robots, throttle, cache and bounded retries.

    The service follows no redirects, so a permitted public host cannot redirect an
    internal scout to an unapproved address. All timing and I/O happen inside M5.
    """

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        minimum_intervals: dict[Source, float] | None = None,
        cache_ttl_s: float = 300.0,
        robots_ttl_s: float = 3600.0,
        timeout_s: float = 10.0,
        max_retries: int = 2,
        backoff_base_s: float = 0.5,
    ) -> None:
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=timeout_s,
            follow_redirects=False,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.9"},
        )
        self._sleep = sleep
        self._clock = clock
        self._intervals = minimum_intervals or {
            source: policy.minimum_interval_s for source, policy in SOURCE_POLICIES.items()
        }
        self._cache_ttl_s = cache_ttl_s
        self._robots_ttl_s = robots_ttl_s
        self._max_retries = max_retries
        self._backoff_base_s = backoff_base_s
        self._cache: dict[tuple[str, int], _CachedResponse] = {}
        self._robots: dict[str, tuple[float, RobotFileParser | None, FetchBlockReason | None]] = {}
        self._last_request: dict[str, float] = {}
        self._host_locks: dict[str, asyncio.Lock] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        now = datetime.now(UTC)
        parsed = urlsplit(str(request.url))
        policy = SOURCE_POLICIES.get(request.source)
        host = (parsed.hostname or "").lower()
        if (
            policy is None
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in {None, 443}
            or parsed.scheme != "https"
            or (policy is not None and host not in policy.hosts)
            or (
                policy is not None
                and not any(
                    parsed.path == prefix.rstrip("/") or parsed.path.startswith(prefix)
                    for prefix in policy.path_prefixes
                )
            )
        ):
            return self._failure(
                request,
                FetchBlockReason.DOMAIN_NOT_ALLOWED,
                now=now,
            )

        cache_key = (str(request.url), request.max_bytes)
        cached = self._cache.get(cache_key)
        if request.use_cache and cached and cached.expires_at > self._clock():
            return cached.response.model_copy(update={"from_cache": True})
        if cached:
            self._cache.pop(cache_key, None)

        robots_ok, robots_error = await self._can_fetch(
            host, str(request.url), policy.minimum_interval_s
        )
        if not robots_ok:
            return self._failure(
                request,
                robots_error or FetchBlockReason.ROBOTS_DISALLOWED,
                now=now,
            )

        response, blocked, retry_after = await self._request_with_backoff(
            str(request.url),
            host,
            policy.minimum_interval_s,
            request.max_bytes,
        )
        if response is None:
            return self._failure(
                request,
                blocked or FetchBlockReason.UPSTREAM_ERROR,
                now=datetime.now(UTC),
                retry_after=retry_after,
            )

        content_type = response.headers.get("content-type")
        status = response.status_code
        ok = 200 <= status < 300
        block_reason = None
        text = response.content.decode(response.encoding or "utf-8", errors="replace")
        removed_instructions = 0
        if ok:
            text, removed_instructions = sanitize_fetched_text(text)
        if not ok:
            block_reason = (
                FetchBlockReason.RATE_LIMITED if status == 429 else FetchBlockReason.UPSTREAM_ERROR
            )
            text = ""

        result = FetchResponse(
            url=request.url,
            ok=ok,
            status_code=status,
            content_type=content_type,
            text=text,
            from_cache=False,
            removed_instructions=removed_instructions,
            blocked=block_reason,
            retry_after_s=retry_after,
            fetched_at=datetime.now(UTC),
        )
        if ok and request.use_cache and self._cache_ttl_s > 0:
            self._remember(cache_key, result)
        return result

    def _remember(self, key: tuple[str, int], response: FetchResponse) -> None:
        if len(self._cache) >= 256:
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = _CachedResponse(
            expires_at=self._clock() + self._cache_ttl_s,
            response=response,
        )

    async def _can_fetch(
        self, host: str, url: str, interval: float
    ) -> tuple[bool, FetchBlockReason | None]:
        cached = self._robots.get(host)
        if cached and cached[0] > self._clock():
            parser, error = cached[1], cached[2]
        else:
            robots_url = f"https://{host}/robots.txt"
            try:
                await self._throttle(host, interval)
                response = await self._client.get(robots_url)
            except httpx.TimeoutException:
                return False, FetchBlockReason.TIMEOUT
            except httpx.HTTPError:
                return False, FetchBlockReason.UPSTREAM_ERROR
            if response.status_code == 404:
                parser, error = None, None
            elif response.status_code in {401, 403}:
                parser, error = None, FetchBlockReason.ROBOTS_DISALLOWED
            elif not 200 <= response.status_code < 300:
                return False, FetchBlockReason.UPSTREAM_ERROR
            elif len(response.content) > MAX_ROBOTS_BYTES:
                return False, FetchBlockReason.TOO_LARGE
            else:
                parser = RobotFileParser(robots_url)
                parser.parse(response.text.splitlines())
                error = None
            self._robots[host] = (self._clock() + self._robots_ttl_s, parser, error)
        if error is not None:
            return False, error
        return parser is None or parser.can_fetch(USER_AGENT, url), None

    async def _throttle(self, host: str, interval: float) -> None:
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        async with lock:
            previous = self._last_request.get(host)
            if previous is not None:
                remaining = interval - (self._clock() - previous)
                if remaining > 0:
                    await self._sleep(remaining)
            self._last_request[host] = self._clock()

    async def _request_with_backoff(
        self, url: str, host: str, interval: float, max_bytes: int
    ) -> tuple[httpx.Response | None, FetchBlockReason | None, float | None]:
        for attempt in range(self._max_retries + 1):
            try:
                await self._throttle(host, interval)
                async with self._client.stream("GET", url) as response:
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            return None, FetchBlockReason.TOO_LARGE, None
                        chunks.append(chunk)
                    response._content = b"".join(chunks)
                if response.status_code in RETRYABLE_STATUSES:
                    retry_after = self._retry_after(response, attempt)
                    if attempt < self._max_retries:
                        await self._sleep(retry_after)
                        continue
                    return (
                        response,
                        FetchBlockReason.RATE_LIMITED
                        if response.status_code == 429
                        else FetchBlockReason.UPSTREAM_ERROR,
                        retry_after,
                    )
                return response, None, None
            except httpx.TimeoutException:
                if attempt == self._max_retries:
                    return None, FetchBlockReason.TIMEOUT, None
                await self._sleep(self._backoff_base_s * (2**attempt))
            except httpx.HTTPError:
                if attempt == self._max_retries:
                    return None, FetchBlockReason.UPSTREAM_ERROR, None
                await self._sleep(self._backoff_base_s * (2**attempt))
        return None, FetchBlockReason.UPSTREAM_ERROR, None

    def _retry_after(self, response: httpx.Response, attempt: int) -> float:
        header = response.headers.get("retry-after")
        if header:
            try:
                return max(0.0, float(header))
            except ValueError:
                try:
                    retry_at = parsedate_to_datetime(header)
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=UTC)
                    return float(max(0.0, (retry_at - datetime.now(UTC)).total_seconds()))
                except (TypeError, ValueError, OverflowError):
                    pass
        return float(self._backoff_base_s * (2**attempt))

    @staticmethod
    def _failure(
        request: FetchRequest,
        reason: FetchBlockReason,
        *,
        now: datetime,
        retry_after: float | None = None,
    ) -> FetchResponse:
        return FetchResponse(
            url=request.url,
            ok=False,
            status_code=None,
            content_type=None,
            text="",
            from_cache=False,
            removed_instructions=0,
            blocked=reason,
            retry_after_s=retry_after,
            fetched_at=now,
        )
