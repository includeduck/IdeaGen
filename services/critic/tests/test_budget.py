from fastapi.testclient import TestClient

from services.critic.src.main import app

client = TestClient(app)


def test_budget_requires_approval_only_when_projected_cost_exceeds_budget() -> None:
    base = {"run_id": "run_1", "spent_usd": 0.8, "budget_usd": 1.0, "action": "deep search"}
    within = client.post("/budget/check", json={**base, "next_step_estimate_usd": 0.2})
    over = client.post("/budget/check", json={**base, "next_step_estimate_usd": 0.21})
    assert within.status_code == over.status_code == 200
    assert within.json()["needs_approval"] is False
    assert within.json()["projected_usd"] == 1.0
    assert over.json()["needs_approval"] is True
    assert over.json()["projected_usd"] == 1.01
