"""Ingestion + search against a throw-away Postgres (pgvector) and the real ONNX models.
Skips when Postgres is not reachable (docker compose --profile lite up -d)."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from idea_schemas.api.internal import SearchFilters, SearchRequest
from sqlalchemy.exc import OperationalError

SERVICE = Path(__file__).resolve().parents[1]
ADMIN_URL = os.environ.get(
    "TEST_DATABASE_ADMIN_URL", "postgresql+psycopg://ideagen:ideagen-dev@localhost:5432/postgres"
)
DB = "ideagen_kb_test"
URL = ADMIN_URL.rsplit("/", 1)[0] + f"/{DB}"
T = "2026-12-01T09:00:00Z"


def _card(i: str, source: str, name: str, body: str, tags: list[str], pub: str | None) -> dict:
    return {
        "id": f"card_{i}",
        "name": name,
        "summary": body.split(".")[0],
        "niche_tags": tags,
        "source": source,
        "url": f"https://example.com/{source}/{i}",
        "published_at": pub,
        "fetched_at": T,
        "text": body,
    }


CARDS = [
    _card(
        "a1",
        "hackernews",
        "Show HN: LectureCards",
        "Turns lecture recordings into flashcards. Students said exporting decks was slow.",
        ["edtech"],
        "2026-03-01",
    ),
    _card(
        "a2",
        "github",
        "acme/invoice-bot",
        "Automates invoice reminders for freelancers who forget to chase late payments.",
        ["fintech"],
        "2025-06-01",
    ),
    _card("a3", "yc", "Edgerun", "Military exoskeletons for logistics teams.", ["hardware"], None),
    _card(
        "a4",
        "hackernews",
        "Ask HN: How do you study from long lectures?",
        "I waste hours rewatching lecture videos to find one explanation before exams.",
        ["edtech"],
        "2026-05-10",
    ),
    _card(
        "a5",
        "github",
        "kitchen/recipe-scaler",
        "Scales recipes for meal prep and generates a shopping list.",
        ["food"],
        "2024-01-01",
    ),
]


@pytest.fixture(scope="module")
def session_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, Path]]:
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(sa.text(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)"))
            c.execute(sa.text(f"CREATE DATABASE {DB}"))
    except OperationalError:
        pytest.skip("Postgres not reachable; run: docker compose --profile lite up -d")
    os.environ["DATABASE_URL"] = URL
    cfg = Config(str(SERVICE / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE / "migrations"))
    command.upgrade(cfg, "head")
    from src import db

    db.engine.cache_clear()
    db.session_factory.cache_clear()

    data = tmp_path_factory.mktemp("raw") / "cards.jsonl"
    lines = [json.dumps(c) for c in CARDS]
    lines += [
        json.dumps(CARDS[0]),  # exact duplicate
        json.dumps({**CARDS[1], "id": "card_zz", "url": "https://example.com/other"}),  # same name
        json.dumps(
            {
                **CARDS[2],
                "id": "card_short",
                "url": "https://x.io/s",
                "name": "Tiny",
                "text": "too short",
            }
        ),
        "{not json",
    ]
    data.write_text("\n".join(lines) + "\n", encoding="utf-8")
    yield URL, data
    db.engine().dispose()
    db.engine.cache_clear()
    db.session_factory.cache_clear()
    with admin.connect() as c:
        c.execute(sa.text(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)"))


def test_ingest_dedupes_and_is_repeatable(session_url: tuple[str, Path]) -> None:
    from src import ingest

    _, data = session_url
    first = ingest.run([data]).as_dict()
    assert first["added"] == 5
    assert first["drop_reasons"] == {
        "duplicate_url": 1,
        "duplicate_name": 1,
        "too_little_text": 1,
        "invalid": 1,
    }
    again = ingest.run([data]).as_dict()
    assert again["added"] == 0 and again["updated"] == 0 and again["unchanged"] == 5


def _search(query: str, **filters: object) -> list[str]:
    from src import search
    from src.db import session_factory

    with session_factory()() as s:
        items = search.search(
            s, SearchRequest(query=query, top_k=3, filters=SearchFilters(**filters))
        )
    return [i.card_id for i in items]


def test_hybrid_search_finds_the_right_cards(session_url: tuple[str, Path]) -> None:
    from src import ingest

    ingest.run([session_url[1]])
    top = _search("students waste time rewatching lectures before exams")
    assert top[0] in {"card_a4", "card_a1"} and {"card_a1", "card_a4"} <= set(top[:3])
    assert _search("chase late invoice payments")[0] == "card_a2"


def test_filters(session_url: tuple[str, Path]) -> None:
    assert set(_search("lectures", sources=["github"])) <= {"card_a2", "card_a5"}
    assert _search("lectures", niches=["edtech"], date_from="2026-04-01") == ["card_a4"]


def test_evidence_lookup_by_citation_id(session_url: tuple[str, Path]) -> None:
    from src import search
    from src.db import session_factory

    with session_factory()() as s:
        items = search.evidence_by_ids(s, ["card_a2#c0", "card_missing#c0", "card_a1#c0"])
    assert [i.evidence_id for i in items] == ["card_a2#c0", "card_a1#c0"]
    assert str(items[1].url) == "https://example.com/hackernews/a1"
