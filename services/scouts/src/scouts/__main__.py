"""On-demand CronJob-compatible scout runner."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime
from typing import Any, Protocol

from .adapters import GitHubScout, HackerNewsScout, ScoutResult, YCombinatorScout
from .client import M5Client


class Scout(Protocol):
    async def collect(self, *, limit: int = 10) -> ScoutResult: ...


async def _run(source: str, limit: int) -> dict[str, Any]:
    async with M5Client(os.environ.get("TOOLS_BASE_URL", "http://tools:8000")) as m5:
        scouts: dict[str, Scout] = {
            "hn": HackerNewsScout(m5),
            "github": GitHubScout(m5),
            "yc": YCombinatorScout(m5),
        }
        result = await scouts[source].collect(limit=limit)
        return {
            "source": source,
            "fetched_at": datetime.now(UTC).isoformat(),
            "cards": [card.model_dump(mode="json") for card in result.cards],
            "errors": result.errors,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect public startup evidence via M5")
    parser.add_argument("--source", choices=("hn", "github", "yc"), required=True)
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100")
    print(json.dumps(asyncio.run(_run(args.source, args.limit)), sort_keys=True))


if __name__ == "__main__":
    main()
