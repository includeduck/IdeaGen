"""On-demand CronJob-compatible scout runner."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Protocol

from idea_schemas import IdeaCard

from .adapters import GitHubScout, HackerNewsScout, ScoutResult, YCombinatorScout
from .client import M5Client


class Scout(Protocol):
    async def collect(self, *, limit: int = 10) -> ScoutResult: ...


async def _run(source: str, limit: int) -> tuple[list[IdeaCard], list[str]]:
    async with M5Client(os.environ.get("TOOLS_URL", "http://tools:8000")) as m5:
        scouts: dict[str, Scout] = {
            "hn": HackerNewsScout(m5),
            "github": GitHubScout(m5),
            "yc": YCombinatorScout(m5),
        }
        selected = list(scouts.values()) if source == "all" else [scouts[source]]
        results = [await scout.collect(limit=limit) for scout in selected]
        return (
            [card for result in results for card in result.cards],
            [f"{result.source.value}: {error}" for result in results for error in result.errors],
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect public startup evidence via M5")
    parser.add_argument("--source", choices=("hn", "github", "yc", "all"), default="all")
    parser.add_argument("--limit", type=int, default=500, help="maximum cards per selected source")
    parser.add_argument("--out", type=Path, help="JSONL output path; defaults to stdout")
    args = parser.parse_args()
    if not 1 <= args.limit <= 5000:
        parser.error("--limit must be between 1 and 5000")
    cards, errors = asyncio.run(_run(args.source, args.limit))
    lines = [json.dumps(card.model_dump(mode="json"), sort_keys=True) for card in cards]
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    else:
        for line in lines:
            print(line)
    for error in errors:
        print(error, file=sys.stderr)
    print(f"Wrote {len(cards)} IdeaCard records", file=sys.stderr)


if __name__ == "__main__":
    main()
