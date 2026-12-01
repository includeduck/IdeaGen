from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from idea_schemas.examples import VERDICT_REQUEST

from services.verdict.src.main import app

ROOT = Path(__file__).resolve().parents[3]


def test_health_ready_and_verdict_endpoints(monkeypatch) -> None:
    monkeypatch.setenv("VERDICT_CONFIG_PATH", str(ROOT / "config" / "verdict.yaml"))
    with TestClient(app) as client:
        assert client.get("/health").json() == {
            "status": "ok",
            "service": "verdict",
            "version": "1.0.0",
        }
        assert client.get("/ready").json() == {
            "ready": True,
            "checks": {"verdict_config": True},
        }
        response = client.post("/verdict", json=VERDICT_REQUEST.model_dump(mode="json"))
    assert response.status_code == 200
    assert response.json()["score"] == 70.5
    assert response.json()["stability"] == "BORDERLINE"


def test_whatif_endpoint_recomputes_verdict(monkeypatch) -> None:
    monkeypatch.setenv("VERDICT_CONFIG_PATH", str(ROOT / "config" / "verdict.yaml"))
    with TestClient(app) as client:
        response = client.post(
            "/whatif",
            json={
                "base": VERDICT_REQUEST.model_dump(mode="json"),
                "changes": [{"dimension": "competition", "new_score": 3.0}],
            },
        )
    assert response.status_code == 200
    assert response.json()["score"] == 73.5
    assert response.json()["stability"] == "STABLE"


def test_bad_config_marks_service_not_ready_and_refuses_decision(monkeypatch) -> None:
    monkeypatch.setenv("VERDICT_CONFIG_PATH", str(ROOT / "missing-verdict.yaml"))
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 503
        response = client.post("/verdict", json=VERDICT_REQUEST.model_dump(mode="json"))
    assert response.status_code == 503


def test_container_default_config_path_is_safe_when_configmap_is_missing(monkeypatch) -> None:
    monkeypatch.delenv("VERDICT_CONFIG_PATH", raising=False)
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 503
