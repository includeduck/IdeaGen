"""Private-to-the-cluster M5 client; M4 never opens internet connections."""

from __future__ import annotations

from typing import Self

import httpx
from idea_schemas import Source
from idea_schemas.api.internal import FetchResponse


class FetchError(RuntimeError):
    """A fetch that M5 blocked or could not complete."""

    def __init__(self, response: FetchResponse) -> None:
        self.response = response
        super().__init__(response.blocked.value if response.blocked else "upstream_error")


class M5Client:
    def __init__(self, base_url: str, *, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(base_url=base_url, timeout=15.0)
        self._owns_client = client is None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def fetch(
        self,
        source: Source,
        url: str,
        *,
        max_bytes: int = 1_000_000,
    ) -> FetchResponse:
        response = await self._client.post(
            "/fetch",
            json={
                "url": url,
                "source": source.value,
                "max_bytes": max_bytes,
                "use_cache": True,
            },
        )
        response.raise_for_status()
        return FetchResponse.model_validate(response.json())

    async def fetch_text(self, source: Source, url: str) -> FetchResponse:
        response = await self.fetch(source, url)
        if not response.ok:
            raise FetchError(response)
        return response
