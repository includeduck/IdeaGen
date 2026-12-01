"""HTTP clients for the services behind the gateway. Addresses come from the environment
(set by the Kubernetes ConfigMap), never hard-coded."""

from __future__ import annotations

import os
from typing import Any

import httpx
from fastapi import HTTPException

TIMEOUT = httpx.Timeout(10.0, connect=3.0)


def _base(var: str, default: str) -> str:
    return os.environ.get(var, default).rstrip("/")


class Upstream:
    def __init__(self, name: str, var: str, default: str) -> None:
        self.name = name
        self.var = var
        self.default = default
        self._client: httpx.Client | None = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(base_url=_base(self.var, self.default), timeout=TIMEOUT)
        return self._client

    def call(self, method: str, path: str, **kw: Any) -> httpx.Response:
        try:
            return self.client.request(method, path, **kw)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=503, detail=f"{self.name} unavailable") from exc

    def json(self, method: str, path: str, ok: tuple[int, ...] = (200, 201), **kw: Any) -> Any:
        r = self.call(method, path, **kw)
        if r.status_code in ok:
            return r.json()
        if r.status_code in (404, 409, 422):
            raise HTTPException(status_code=r.status_code, detail=_detail(r))
        raise HTTPException(status_code=502, detail=f"{self.name} returned {r.status_code}")

    def ready(self) -> bool:
        try:
            return self.client.get("/ready", timeout=2.0).status_code == 200
        except httpx.HTTPError:
            return False


def _detail(r: httpx.Response) -> Any:
    try:
        body = r.json()
    except ValueError:
        return r.text
    return body.get("detail", body) if isinstance(body, dict) else body


profile = Upstream("profile", "PROFILE_URL", "http://profile:8000")
orchestrator = Upstream("orchestrator", "ORCHESTRATOR_URL", "http://orchestrator:8000")
