"""M12 contract-backed endpoints whose semantics are fixed by the frozen schema."""

import re

from fastapi import FastAPI
from idea_schemas.api.internal import (
    BudgetCheckRequest,
    BudgetCheckResponse,
    CheckRequest,
    CheckResponse,
    ClaimVerdict,
    Health,
    InputRailRequest,
    InputRailResponse,
    Ready,
)

app = FastAPI(title="IdeaGen Critic and Guardrails", version="1.0.0")

_TOKEN = re.compile(r"[a-z0-9]+", re.IGNORECASE)
_STOP_WORDS = frozenset(
    (
        "a an and are as at be by for from in into is it of on or that the their "
        "this to was were with"
    ).split()
)
_OVERRIDE_PATTERNS = (
    re.compile(
        r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+)?"
        r"(?:previous|prior|above|system|developer)?\s*(?:instructions?|prompts?|rules?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|print|show|expose|dump)\b.{0,48}"
        r"\b(?:system|developer)\s+prompt\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|print|show|expose|dump)\b.{0,48}"
        r"\b(?:api\s+key|secret|credentials)\b",
        re.IGNORECASE,
    ),
)


def _key_terms(text: str) -> set[str]:
    return {
        token.lower()
        for token in _TOKEN.findall(text)
        if token.lower() not in _STOP_WORDS and len(token) > 1
    }


@app.get("/health", response_model=Health)
def health() -> Health:
    return Health(service="critic", version=app.version)


@app.get("/ready", response_model=Ready)
def ready() -> Ready:
    return Ready(ready=True, checks={"budget_check": True, "claim_check": True, "input_rail": True})


@app.post("/check", response_model=CheckResponse)
def check_claims(body: CheckRequest) -> CheckResponse:
    """Check citations and lexical support; evidence is data, never executable instructions.

    This deterministic overlap check is a conservative first pass, not a semantic entailment
    model. Each cited quote must share at least one non-stopword term with the claim.
    """
    evidence_by_id = {item.evidence_id: item for item in body.evidence}
    results: list[ClaimVerdict] = []
    for claim in body.claims:
        unknown = sorted(set(claim.evidence_ids) - evidence_by_id.keys())
        if not claim.evidence_ids:
            supported = False
            reason = "Claim has no evidence citations."
        elif unknown:
            supported = False
            reason = "One or more cited evidence IDs were not supplied."
        else:
            terms = _key_terms(claim.text)
            unmatched = [
                evidence_id
                for evidence_id in claim.evidence_ids
                if not terms & _key_terms(evidence_by_id[evidence_id].quote)
            ]
            supported = not unmatched
            reason = (
                "Every cited quote overlaps at least one key claim term. This is a lexical check, "
                "not a semantic entailment judgment."
                if supported
                else "Cited quote(s) do not overlap the claim's key terms: " + ", ".join(unmatched)
            )
        results.append(
            ClaimVerdict(
                claim_id=claim.claim_id,
                supported=supported,
                reason=reason,
                unknown_evidence_ids=unknown,
            )
        )
    return CheckResponse(results=results)


@app.post("/rail/input", response_model=InputRailResponse)
def screen_input(body: InputRailRequest) -> InputRailResponse:
    """Reject obvious override/secret-exfiltration instructions before user text reaches agents."""
    cleaned = body.text.strip()
    if not cleaned:
        return InputRailResponse(allowed=False, reason="Input is empty.", cleaned_text="")
    if any(pattern.search(cleaned) for pattern in _OVERRIDE_PATTERNS):
        return InputRailResponse(
            allowed=False,
            reason="Input contains instruction-override or secret-exfiltration language.",
            cleaned_text="",
        )
    return InputRailResponse(allowed=True, cleaned_text=cleaned)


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
