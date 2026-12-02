"""M7 on synthetic cards: clusters separate, names are distinctive, YC batches become months,
trends and gaps follow the rules."""

from __future__ import annotations

from datetime import date

import numpy as np
from src import niches as nm

TODAY = date(2026, 12, 2)


def card(
    i: int,
    src: str,
    name: str,
    summary: str,
    axis: int,
    pub: date | None = None,
    tags: list[str] | None = None,
    chunk: str = "",
) -> nm.Card:
    v = np.zeros(8)
    v[axis] = 1.0
    v[(axis + 1) % 8] = 0.05 * (i % 3)
    return nm.Card(
        id=f"card_{i:04d}",
        source=src,
        name=name,
        summary=summary,
        tags=tags or [],
        published=pub,
        vec=v,
        first_chunk=chunk,
    )


def corpus() -> list[nm.Card]:
    cs = []
    for i in range(12):  # edtech: rising GitHub launches over the last months + HN pain
        cs.append(
            card(
                i,
                "github",
                f"flashcards-{i}",
                "flashcards study students exam",
                0,
                pub=date(2026, 1 + i % 11, 5),
            )
        )
    for i in range(12, 16):
        cs.append(
            card(
                i,
                "hackernews",
                "Ask HN: studying",
                "students waste hours, slow tools",
                0,
                pub=date(2026, 11, 28),
                chunk="I hate rewatching lectures",
            )
        )
    for i in range(16, 30):  # robotics: YC-funded, batch tags only
        cs.append(
            card(
                i,
                "yc",
                f"Robo{i}",
                "warehouse robots robotics automation",
                3,
                tags=["yc", "Summer 2024"],
            )
        )
    return cs


def test_clusters_names_and_series() -> None:
    ns = nm.build(corpus(), TODAY, k=2)
    assert sorted(n.size for n in ns) == [14, 16]
    edu = next(n for n in ns if "students" in n.terms or "flashcards" in n.terms)
    robo = next(n for n in ns if n is not edu)
    assert "robots" in robo.terms or "warehouse" in robo.terms or "robotics" in robo.terms
    assert robo.series == {"2024-06": {"launches": 14, "mentions": 0}}  # Summer 2024 -> June
    assert edu.series["2026-11"]["mentions"] == 4


def test_gap_needs_complaints_and_few_products() -> None:
    ns = nm.build(corpus(), TODAY, k=2)
    gs = nm.gaps(ns)
    assert len(gs) == 1 and gs[0].complaint_count == 4 and gs[0].product_count == 12
    assert gs[0].gap_evidence[0].endswith("#c0")


def test_slope_and_labels() -> None:
    assert nm.slope([0, 0, 0]) == 0.0
    assert nm.slope([1, 2, 3, 4, 5, 6]) > 0.1
    assert nm.slope([6, 5, 4, 3, 2, 1]) < -0.1
    assert nm.card_month(card(1, "yc", "x", "y", 0, tags=["Winter 2009"])) == "2009-01"
    assert nm.last_months(TODAY, 3) == ["2026-10", "2026-11", "2026-12"]


def test_kmeans_is_deterministic() -> None:
    x = np.random.default_rng(0).normal(size=(60, 5))
    assert (nm.kmeans(x, 4) == nm.kmeans(x, 4)).all()


# ---------------------------------------------------------------- start-up retry (cold start)


def test_build_retries_until_postgres_is_up(monkeypatch) -> None:
    """Postgres refuses twice (cold start), then works: the niches get built and /ready turns
    true without anyone calling /rebuild."""
    import threading

    from fastapi.testclient import TestClient
    from src import main

    calls = {"n": 0}

    def load() -> list[nm.Card]:
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("connection refused")
        return corpus()

    monkeypatch.setattr(main, "load_cards", load)
    monkeypatch.setattr(main, "RETRY_FIRST_S", 0.01)
    monkeypatch.setattr(
        main, "_state", {"niches": [], "by_card": {}, "built_at": None, "error": None}
    )
    stop = threading.Event()
    main.build_until_ready(stop)
    assert calls["n"] == 3 and main._state["niches"] and main._state["error"] is None
    with TestClient(main.app) as tc:  # the app's own start-up thread finds them built too
        assert tc.get("/ready").json()["ready"] is True
        assert tc.get("/niches").json()["error"] is None


def test_empty_kb_keeps_retrying_and_stop_ends_it(monkeypatch) -> None:
    import threading

    from src import main

    seen = []
    stop = threading.Event()

    def load() -> list[nm.Card]:
        seen.append(1)
        if len(seen) == 2:
            stop.set()  # e.g. the pod shuts down while the KB is still empty
        return []

    monkeypatch.setattr(main, "load_cards", load)
    monkeypatch.setattr(main, "RETRY_FIRST_S", 0.01)
    monkeypatch.setattr(
        main, "_state", {"niches": [], "by_card": {}, "built_at": None, "error": None}
    )
    main.build_until_ready(stop)
    assert len(seen) == 2 and main._state["niches"] == []
    assert main._state["error"] == "knowledge base has no cards yet"
