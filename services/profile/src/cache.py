"""Redis verdict cache. Keys include the profile, rubric and config versions, so a change to
any of them can never return a stale verdict (guide 12). Redis being down disables the cache;
it never fails a request."""

from __future__ import annotations

import hashlib
import logging
import os
from functools import lru_cache

import redis
from idea_schemas import Verdict

from .api_models import CacheKey

log = logging.getLogger(__name__)
TTL_S = int(os.environ.get("VERDICT_CACHE_TTL_S", str(24 * 3600)))


@lru_cache(maxsize=1)
def client() -> redis.Redis | None:
    url = os.environ.get("REDIS_URL")
    if not url:
        return None
    return redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)


def key(k: CacheKey) -> str:
    raw = f"{k.idea_id}|{k.version}|p{k.profile_version}|{k.rubrics_version}|{k.config_version}"
    return "verdict:" + hashlib.sha256(raw.encode()).hexdigest()[:32]


def get(k: CacheKey) -> Verdict | None:
    c = client()
    if c is None:
        return None
    try:
        raw = c.get(key(k))
    except redis.RedisError as exc:
        log.warning("cache get failed: %s", exc)
        return None
    return Verdict.model_validate_json(raw) if raw else None


def put(k: CacheKey, v: Verdict) -> None:
    c = client()
    if c is None:
        return
    try:
        c.set(key(k), v.model_dump_json(), ex=TTL_S)
    except redis.RedisError as exc:
        log.warning("cache put failed: %s", exc)


def healthy() -> bool:
    c = client()
    if c is None:
        return False
    try:
        return bool(c.ping())
    except redis.RedisError:
        return False
