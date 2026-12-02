"""Claim checking for Challenge and the debate: asks M12 ``POST /check``; while M12's check is not
deployed it falls back to the same deterministic rule locally, and the trace says which was used.

Rule: a claim is supported only if every cited id resolves to evidence we hold AND the quotes
share enough content words with the claim (so a citation must actually be about the claim).
"""

from __future__ import annotations

import os
import re
from typing import Any

from idea_schemas import EvidenceItem
from idea_schemas.api.internal import CheckRequest, CheckResponse, Claim, ClaimVerdict

CRITIC_URL = os.environ.get("CRITIC_URL", "http://critic:8000").rstrip("/")
STOP = set(
    """a an the and or of for to in on with by from at as is are be it its this that
these those has have had not no but if then than so such can could would should will may might
very more most less few many much some any all each other into over under about there their they
them we our you your i he she his her which who what when where why how idea product users user
""".split()
)
MIN_OVERLAP = 2


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", text.lower()) if w not in STOP}


def local_check(req: CheckRequest) -> CheckResponse:
    by_id = {e.evidence_id: e for e in req.evidence}
    out = []
    for c in req.claims:
        unknown = [i for i in c.evidence_ids if i not in by_id]
        if not c.evidence_ids or unknown:
            out.append(
                ClaimVerdict(
                    claim_id=c.claim_id,
                    supported=False,
                    reason="cites no evidence"
                    if not c.evidence_ids
                    else "cites evidence that does not exist",
                    unknown_evidence_ids=unknown,
                )
            )
            continue
        quotes = " ".join(by_id[i].quote for i in c.evidence_ids)
        overlap = _words(c.text) & _words(quotes)
        ok = len(overlap) >= MIN_OVERLAP
        out.append(
            ClaimVerdict(
                claim_id=c.claim_id,
                supported=ok,
                reason=(
                    f"evidence mentions {', '.join(sorted(overlap)[:5])}"
                    if ok
                    else "cited evidence does not mention what the claim says"
                ),
            )
        )
    return CheckResponse(results=out)


def check(
    http: Any, claims: list[Claim], evidence: list[EvidenceItem], run_id: str | None
) -> tuple[CheckResponse, str]:
    """Returns (verdicts, which checker was used: "m12" or "local")."""
    req = CheckRequest(claims=claims, evidence=evidence, run_id=run_id)
    try:
        r = http.post(f"{CRITIC_URL}/check", json=req.model_dump(mode="json"), timeout=30)
        if r.status_code == 200:
            return CheckResponse.model_validate(r.json()), "m12"
    except Exception:
        pass
    return local_check(req), "local"
