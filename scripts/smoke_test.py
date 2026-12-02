"""Smoke test against a deployed system: register, profile, validate, wait for a verdict.

    python3 scripts/smoke_test.py                   # BASE_URL defaults to http://localhost:8081/api
    BASE_URL=http://k3d-ideagen-serverlb/api python3 scripts/smoke_test.py   # from Jenkins

Standard library only, so it runs in the Jenkins container. Exit code 1 on any failure.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
from typing import Any

BASE = os.environ.get("BASE_URL", "http://localhost:8081/api").rstrip("/")
# a real Validate run makes ~12 paced model calls (and retries when the free tier is busy)
TIMEOUT_S = float(os.environ.get("SMOKE_TIMEOUT_S", "600"))


def call(method: str, path: str, body: Any = None, token: str | None = None) -> tuple[int, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("content-type", "application/json")
    if token:
        req.add_header("authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def check(cond: bool, msg: str) -> None:
    print(("ok   " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        sys.exit(1)


def main() -> None:
    deadline = time.monotonic() + TIMEOUT_S
    while True:
        try:
            status, _ = call("GET", "/ready")
        except (urllib.error.URLError, OSError):
            status = 0
        if status == 200 or time.monotonic() > deadline:
            break
        time.sleep(3)
    check(status == 200, f"gateway /ready -> {status}")

    email = f"smoke-{secrets.token_hex(4)}@example.com"
    status, tok = call("POST", "/auth/register", {"email": email, "password": secrets.token_hex(8)})
    check(status == 201, f"register -> {status}")
    token = tok["access_token"]

    status, _ = call("GET", "/profile")
    check(status == 401, f"no token -> {status}")

    profile = {
        "skills": ["python"],
        "hours_per_week": 10,
        "weeks_available": 12,
        "team_size": 2,
        "goal": "portfolio",
    }
    status, p = call("PUT", "/profile", profile, token)
    check(status == 200 and p["profile_version"] == 1, f"save profile -> {status}")

    idea = {
        "title": "Smoke test idea",
        "description": "Checks the deployed Validate path end to end",
    }
    status, run = call("POST", "/validate", idea, token)
    check(status == 202, f"validate -> {status}")

    while time.monotonic() < deadline:
        status, r = call("GET", f"/runs/{run['run_id']}", token=token)
        if status == 200 and r["status"] in ("done", "failed", "stopped_budget"):
            break
        time.sleep(1)
    check(
        status == 200 and r["status"] == "done",
        f"run finished -> {r.get('status')} {r.get('error')}",
    )
    v = r["verdict"]
    check(
        v["verdict"] in ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"),
        f"verdict {v['verdict']} score {v['score']}",
    )
    print("smoke test passed")


if __name__ == "__main__":
    main()
