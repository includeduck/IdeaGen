"""M12 contract-backed endpoints whose semantics are fixed by the frozen schema."""

from fastapi import FastAPI
from idea_schemas.api.internal import BudgetCheckRequest, BudgetCheckResponse, Health, Ready

app = FastAPI(title="IdeaGen Critic and Guardrails", version="1.0.0")


@app.get("/health", response_model=Health)
def health() -> Health:
    return Health(service="critic", version=app.version)


@app.get("/ready", response_model=Ready)
def ready() -> Ready:
    return Ready(ready=True, checks={"budget_check": True})


@app.post("/budget/check", response_model=BudgetCheckResponse)
def check_budget(body: BudgetCheckRequest) -> BudgetCheckResponse:
    projected = body.spent_usd + body.next_step_estimate_usd
    needs_approval = projected > body.budget_usd
    message = (
        f"Approval required for {body.action}: projected ${projected:.2f} exceeds "
        f"the ${body.budget_usd:.2f} budget."
        if needs_approval
        else "The estimated next step stays within budget."
    )
    return BudgetCheckResponse(
        needs_approval=needs_approval, projected_usd=projected, message=message
    )
