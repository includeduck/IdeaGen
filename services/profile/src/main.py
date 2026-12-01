"""M2 internal API. Routes only: validation via contracts, then one service call."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from idea_schemas import StudentProfile
from idea_schemas.api.gateway import IdeaSummary, IdeaVersionOut, ProfileUpdate
from idea_schemas.api.gateway import Run as RunOut
from idea_schemas.api.internal import Health, Ready
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import cache, services
from .api_models import (
    CacheKey,
    CacheLookup,
    EmailLookup,
    IdeaCreate,
    IdeaRef,
    RunCreate,
    RunPatch,
    UserCreate,
    UserOut,
    UserWithHash,
    VersionCreate,
)
from .db.session import engine, get_session

app = FastAPI(title="IdeaGen M2 Profile, Session and Cache", version="1.0.0")
DB = Annotated[Session, Depends(get_session)]


@app.exception_handler(services.NotFoundError)
def _not_found(_: Request, exc: services.NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"error": "not_found", "detail": str(exc)})


@app.exception_handler(services.ConflictError)
def _conflict(_: Request, exc: services.ConflictError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"error": "conflict", "detail": str(exc)})


@app.get("/health")
def health() -> Health:
    return Health(service="profile", version=app.version)


@app.get("/ready")
def ready(response: Response) -> Ready:
    try:
        with engine().connect() as c:
            c.execute(text("SELECT 1 FROM users LIMIT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    if not db_ok:
        response.status_code = 503
    # Redis is optional: when it is down the cache is skipped, so it does not gate readiness.
    return Ready(ready=db_ok, checks={"postgres": db_ok, "redis": cache.healthy()})


@app.post("/users", status_code=201)
def create_user(body: UserCreate, s: DB) -> UserOut:
    return services.create_user(s, body)


@app.post("/users/lookup")
def user_lookup(body: EmailLookup, s: DB) -> UserWithHash:
    """POST, not GET /users/{email}, so email addresses never appear in access logs."""
    return services.user_by_email(s, str(body.email))


@app.get("/profiles/{user_id}")
def get_profile(user_id: str, s: DB) -> StudentProfile:
    return services.get_profile(s, user_id)


@app.put("/profiles/{user_id}")
def put_profile(user_id: str, body: ProfileUpdate, s: DB) -> StudentProfile:
    return services.put_profile(s, user_id, body)


@app.post("/ideas", status_code=201)
def create_idea(body: IdeaCreate, s: DB) -> IdeaRef:
    return services.create_idea(s, body)


@app.post("/ideas/{idea_id}/versions", status_code=201)
def add_version(idea_id: str, body: VersionCreate, s: DB) -> IdeaRef:
    return services.add_version(s, idea_id, body)


@app.get("/ideas")
def list_ideas(user_id: str, s: DB) -> list[IdeaSummary]:
    return services.list_ideas(s, user_id)


@app.get("/ideas/{idea_id}/versions")
def list_versions(idea_id: str, s: DB) -> list[IdeaVersionOut]:
    return services.list_versions(s, idea_id)


@app.get("/ideas/{idea_id}/owner")
def idea_owner(idea_id: str, s: DB) -> dict[str, str]:
    return {"user_id": services.idea_owner(s, idea_id)}


@app.post("/runs", status_code=201)
def create_run(body: RunCreate, s: DB) -> RunOut:
    return services.create_run(s, body)


@app.get("/runs/{run_id}")
def get_run(run_id: str, s: DB) -> RunOut:
    return services.get_run(s, run_id)


@app.get("/runs/{run_id}/owner")
def run_owner(run_id: str, s: DB) -> dict[str, str]:
    return {"user_id": services.run_owner(s, run_id)}


@app.patch("/runs/{run_id}")
def patch_run(run_id: str, body: RunPatch, s: DB) -> RunOut:
    return services.patch_run(s, run_id, body)


@app.post("/cache/verdict/lookup")
def cache_lookup(body: CacheKey, response: Response) -> CacheLookup:
    out = services.cache_lookup(body)
    response.headers["X-Cache"] = "hit" if out.hit else "miss"
    return out
