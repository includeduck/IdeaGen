from fastapi.testclient import TestClient
from idea_schemas import Source

from services.tools.src.main import app


def test_fetch_endpoint_returns_frozen_block_response_without_external_access() -> None:
    with TestClient(app) as client:
        assert client.get("/ready").json() == {
            "ready": True,
            "checks": {"fetch_client": True, "hosted_model": False},  # no key in tests
        }
        response = client.post(
            "/fetch",
            json={"url": "https://example.com/page", "source": Source.GITHUB.value},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert payload["blocked"] == "domain_not_allowed"
    assert payload["text"] == ""
