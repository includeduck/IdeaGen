"""M2 API tests against a migrated throw-away Postgres database (skips if Postgres is down)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from idea_schemas.examples import VERDICT
from sqlalchemy.exc import OperationalError

SERVICE = Path(__file__).resolve().parents[1]
ADMIN_URL = os.environ.get(
    "TEST_DATABASE_ADMIN_URL", "postgresql+psycopg://ideagen:ideagen-dev@localhost:5432/postgres"
)
DB = "ideagen_api_test"
URL = ADMIN_URL.rsplit("/", 1)[0] + f"/{DB}"
HASH = "$argon2id$v=19$m=65536,t=3,p=4$abcdefghijklmnop$qrstuvwxyz0123456789"


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(sa.text(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)"))
            c.execute(sa.text(f"CREATE DATABASE {DB}"))
    except OperationalError:
        pytest.skip("Postgres not reachable; run: docker compose --profile lite up -d")
    os.environ["DATABASE_URL"] = URL
    os.environ.pop("REDIS_URL", None)
    cfg = Config(str(SERVICE / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE / "migrations"))
    command.upgrade(cfg, "head")

    from src.db import session

    session.engine.cache_clear()
    session._factory.cache_clear()
    from src.main import app

    with TestClient(app) as tc:
        yield tc
    session.engine().dispose()
    session.engine.cache_clear()
    session._factory.cache_clear()
    with admin.connect() as c:
        c.execute(sa.text(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)"))


PROFILE = {
    "skills": ["python"],
    "hours_per_week": 10,
    "weeks_available": 12,
    "team_size": 2,
    "goal": "portfolio",
}


def _user(client: TestClient, email: str) -> str:
    r = client.post("/users", json={"email": email, "password_hash": HASH})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_health_and_ready(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"
    r = client.get("/ready")
    assert r.status_code == 200 and r.json()["checks"]["postgres"] is True


def test_user_create_duplicate_and_lookup(client: TestClient) -> None:
    uid = _user(client, "Dup@Example.com")
    assert uid.startswith("u_")
    assert (
        client.post("/users", json={"email": "dup@example.com", "password_hash": HASH}).status_code
        == 409
    )
    got = client.post("/users/lookup", json={"email": "DUP@example.com"}).json()
    assert got["id"] == uid and got["password_hash"] == HASH
    assert client.post("/users/lookup", json={"email": "nobody@example.com"}).status_code == 404


def test_profile_versions_bump_on_every_edit(client: TestClient) -> None:
    uid = _user(client, "p@example.com")
    assert client.get(f"/profiles/{uid}").status_code == 404
    first = client.put(f"/profiles/{uid}", json=PROFILE).json()
    assert first["profile_version"] == 1 and first["user_id"] == uid
    second = client.put(f"/profiles/{uid}", json={**PROFILE, "hours_per_week": 20}).json()
    assert second["profile_version"] == 2 and second["hours_per_week"] == 20
    assert client.put(f"/profiles/{uid}", json={**PROFILE, "goal": "fame"}).status_code == 422


def test_idea_versions_run_and_verdict_flow(client: TestClient) -> None:
    uid = _user(client, "flow@example.com")
    client.put(f"/profiles/{uid}", json=PROFILE)
    ref = client.post(
        "/ideas", json={"user_id": uid, "title": "Lecture cards", "origin": "own", "text": "v1"}
    ).json()
    assert ref["version"] == 1
    v2 = client.post(
        f"/ideas/{ref['idea_id']}/versions", json={"text": "v2", "change_note": "narrower"}
    )
    assert v2.json()["version"] == 2

    run = client.post(
        "/runs",
        json={
            "user_id": uid,
            "kind": "validate",
            "idea_id": ref["idea_id"],
            "version": 2,
            "budget_usd": 0.15,
            "profile_version": 1,
            "rubrics_version": "r1",
        },
    ).json()
    assert run["status"] == "queued" and run["run_id"].startswith("run_")

    verdict = VERDICT.model_copy(
        update={"idea_id": ref["idea_id"], "version": 2, "run_id": run["run_id"]}
    ).model_dump(mode="json")
    done = client.patch(f"/runs/{run['run_id']}", json={"status": "done", "verdict": verdict})
    assert done.status_code == 200, done.text
    assert done.json()["verdict"]["score"] == 70.5

    ideas = client.get("/ideas", params={"user_id": uid}).json()
    assert ideas[0]["latest_version"] == 2 and ideas[0]["latest_verdict"] == "GO"
    versions = client.get(f"/ideas/{ref['idea_id']}/versions").json()
    assert [v["version"] for v in versions] == [1, 2]
    assert versions[0]["verdict"] is None and versions[1]["verdict"]["verdict"] == "GO"
    assert client.get(f"/runs/{run['run_id']}/owner").json()["user_id"] == uid


def test_cache_lookup_without_redis_is_a_visible_miss(client: TestClient) -> None:
    r = client.post(
        "/cache/verdict/lookup",
        json={
            "idea_id": "idea_x",
            "version": 1,
            "profile_version": 1,
            "rubrics_version": "r1",
            "config_version": "verdict_config@v1",
        },
    )
    assert r.json() == {"hit": False, "verdict": None} and r.headers["X-Cache"] == "miss"
