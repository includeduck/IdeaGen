"""Placeholder for a module that is not built yet (thin end-to-end slice, plan Day 2).

One image, deployed once per missing module with SERVICE_NAME set. It answers the probes so
the whole topology (Services, NetworkPolicy, Ingress) can be wired and tested early, and
returns 501 for everything else. Each Deployment switches to the real image when its module
lands.
"""

from __future__ import annotations

import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from idea_schemas.api.internal import Health, Ready

NAME = os.environ.get("SERVICE_NAME", "stub")
app = FastAPI(title=f"IdeaGen stub: {NAME}", version="0.0.1")


@app.get("/health")
def health() -> Health:
    return Health(service=NAME, version="stub")


@app.get("/ready")
def ready() -> Ready:
    return Ready(ready=True, checks={"stub": True})


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def not_built(path: str, request: Request) -> JSONResponse:
    return JSONResponse(
        {"error": "not_implemented", "detail": f"{NAME} is a stub; /{path} is not built yet"},
        status_code=501,
    )
