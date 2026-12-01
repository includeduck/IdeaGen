"""Token-bucket rate limiting per client (user id when logged in, else IP).

Buckets live in process memory, so each gateway replica limits independently; with N replicas
the effective limit is up to N times higher. Good enough for this project; documented in the
README as a known limit.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass

from fastapi import HTTPException, Request


@dataclass
class _Bucket:
    tokens: float
    updated: float


class RateLimiter:
    def __init__(self, rate_per_min: float, burst: int) -> None:
        self.rate = rate_per_min / 60.0
        self.burst = float(burst)
        self._buckets: dict[str, _Bucket] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> tuple[bool, float]:
        """Take one token. Returns (allowed, seconds until the next token)."""
        t = time.monotonic() if now is None else now
        with self._lock:
            b = self._buckets.get(key) or _Bucket(self.burst, t)
            b.tokens = min(self.burst, b.tokens + (t - b.updated) * self.rate)
            b.updated = t
            if b.tokens >= 1:
                b.tokens -= 1
                self._buckets[key] = b
                return True, 0.0
            self._buckets[key] = b
            return False, (1 - b.tokens) / self.rate


general = RateLimiter(float(os.environ.get("RATE_LIMIT_PER_MIN", "120")), burst=30)
runs = RateLimiter(float(os.environ.get("RUN_RATE_LIMIT_PER_MIN", "6")), burst=3)
"""Starting a run costs model calls, so it has a much tighter limit."""


def client_key(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")
    return ip


def enforce(limiter: RateLimiter, key: str) -> None:
    ok, wait = limiter.allow(key)
    if not ok:
        raise HTTPException(
            status_code=429,
            detail="rate limited",
            headers={"Retry-After": str(max(1, int(wait + 0.999)))},
        )
