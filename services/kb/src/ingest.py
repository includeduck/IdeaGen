"""M6i ingestion: scout JSONL (one IdeaCard per line) -> clean -> dedupe -> chunk -> embed ->
upsert. Re-running on the same files adds nothing (unchanged cards are skipped by content
hash), so the job is safe to repeat.

    python -m src.ingest data/raw/*.jsonl            # from services/kb, DATABASE_URL set
"""

from __future__ import annotations

import argparse
import gzip
import json
import secrets
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from idea_schemas import IdeaCard
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import ml, text
from .db import Card, CardSource, Chunk, IngestionRun, session_factory

MIN_TEXT_CHARS = 20


@dataclass
class Report:
    read: int = 0
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    dropped: Counter[str] = field(default_factory=Counter)

    def as_dict(self) -> dict[str, object]:
        return {
            "read": self.read,
            "added": self.added,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "dropped": sum(self.dropped.values()),
            "drop_reasons": dict(self.dropped),
        }


def read_cards(paths: Iterable[Path], report: Report) -> list[IdeaCard]:
    """Validate every line; drop invalid, empty and duplicate cards (by id, url, and
    normalised name within a source), keeping the first occurrence."""
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    seen_names: set[tuple[str, str]] = set()
    out: list[IdeaCard] = []
    for path in paths:
        raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
        for line in raw.decode("utf-8").splitlines():
            if not line.strip():
                continue
            report.read += 1
            try:
                card = IdeaCard.model_validate(json.loads(line))
            except (ValidationError, json.JSONDecodeError):
                report.dropped["invalid"] += 1
                continue
            body = text.clean(card.text)
            if len(body) < MIN_TEXT_CHARS:
                report.dropped["too_little_text"] += 1
                continue
            url = str(card.url).rstrip("/")
            key = (card.source.value, text.norm_name(card.name))
            if card.id in seen_ids or url in seen_urls:
                report.dropped["duplicate_url"] += 1
                continue
            if key in seen_names:
                report.dropped["duplicate_name"] += 1
                continue
            seen_ids.add(card.id)
            seen_urls.add(url)
            seen_names.add(key)
            out.append(card.model_copy(update={"text": body, "summary": text.clean(card.summary)}))
    return out


def upsert(s: Session, cards: list[IdeaCard], report: Report) -> None:
    existing = dict(s.execute(select(Card.id, Card.content_hash)).all())
    pending: list[tuple[IdeaCard, str, list[str]]] = []
    for c in cards:
        doc = text.card_document(c.name, c.summary, c.text)
        h = text.content_hash(c.name, c.summary, c.text, ",".join(c.niche_tags))
        if existing.get(c.id) == h:
            report.unchanged += 1
            continue
        pending.append((c, h, text.chunk(doc)))

    flat = [ch for _, _, chunks in pending for ch in chunks]
    vectors = iter(ml.embed_passages(flat)) if flat else iter(())
    now = datetime.now(UTC)
    for c, h, chunks in pending:
        row = {
            "id": c.id,
            "name": c.name[:200],
            "summary": c.summary,
            "problem": c.problem,
            "customer": c.customer,
            "niche_tags": list(c.niche_tags),
            "stage": c.stage,
            "funding_usd": c.funding_usd,
            "source": c.source.value,
            "url": str(c.url),
            "published_at": c.published_at,
            "fetched_at": c.fetched_at,
            "text": c.text,
            "content_hash": h,
            "updated_at": now,
        }
        stmt = insert(Card).values(**row)
        s.execute(stmt.on_conflict_do_update(index_elements=[Card.id], set_=row))
        s.execute(
            insert(CardSource)
            .values(card_id=c.id, url=str(c.url), platform=c.source.value, fetched_at=c.fetched_at)
            .on_conflict_do_nothing()
        )
        s.execute(delete(Chunk).where(Chunk.card_id == c.id))
        for i, chunk_text in enumerate(chunks):
            s.add(
                Chunk(
                    chunk_id=f"{c.id}#c{i}",
                    card_id=c.id,
                    idx=i,
                    text=chunk_text,
                    embedding=next(vectors),
                    source=c.source.value,
                    niche_tags=list(c.niche_tags),
                    published_at=c.published_at,
                )
            )
        if c.id in existing:
            report.updated += 1
        else:
            report.added += 1


def run(paths: list[Path]) -> Report:
    report = Report()
    started = datetime.now(UTC)
    cards = read_cards(paths, report)
    with session_factory()() as s:
        upsert(s, cards, report)
        d = report.as_dict()
        s.add(
            IngestionRun(
                run_id=f"ing_{secrets.token_hex(5)}",
                source=",".join(p.name for p in paths),
                started_at=started,
                finished_at=datetime.now(UTC),
                read=report.read,
                added=report.added,
                updated=report.updated,
                unchanged=report.unchanged,
                dropped=int(d["dropped"]),  # type: ignore[call-overload]
                drop_reasons=dict(report.dropped),
            )
        )
        s.commit()
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="+", type=Path)
    args = ap.parse_args(argv)
    missing = [p for p in args.files if not p.exists()]
    if missing:
        print(f"missing: {missing}", file=sys.stderr)
        return 2
    print(json.dumps(run(args.files).as_dict()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
