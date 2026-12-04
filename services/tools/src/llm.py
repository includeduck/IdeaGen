"""M5 hosted-model proxy. Only M5 has internet egress (NetworkPolicy) and only M5 holds the API
key, so every model call in the system goes through here.

Models are tried in order (HOSTED_MODEL_NAME, then HOSTED_MODEL_FALLBACKS): free models are often
rate-limited or return empty content, so a 429, 5xx, timeout or empty reply moves on to the next
model. The caller still validates the content against its schema.
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Awaitable, Callable

import httpx
from idea_schemas.api.internal import LLMAttempt, LLMRequest, LLMResponse

TIMEOUT = httpx.Timeout(float(os.environ.get("HOSTED_MODEL_TIMEOUT_S", "45")), connect=5.0)
RETRY_AFTER_S = float(os.environ.get("HOSTED_MODEL_RETRY_AFTER_S", "6"))
MIN_INTERVAL_S = float(os.environ.get("HOSTED_MODEL_MIN_INTERVAL_S", "3.2"))
"""Free models allow ~20 requests/minute. One Validate run makes ~10 calls within seconds, which
got most of them rejected; spacing sends >= 3.2 s apart (~18/min) queues them instead."""
ALLOWED_HOSTS = {"openrouter.ai", "generativelanguage.googleapis.com"}
"""OpenRouter, or Google AI Studio's OpenAI-compatible endpoint
(https://generativelanguage.googleapis.com/v1beta/openai). Anything else is refused at start-up."""


def _models() -> list[str]:
    primary = os.environ.get("HOSTED_MODEL_NAME", "").strip()
    rest = [m.strip() for m in os.environ.get("HOSTED_MODEL_FALLBACKS", "").split(",")]
    return [m for m in [primary, *rest] if m]


def configured() -> bool:
    return bool(os.environ.get("HOSTED_MODEL_API_KEY") and _models())


class LLMProxy:
    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._sleep = sleep
        self._send_lock = asyncio.Lock()
        self._last_send = 0.0
        base = os.environ.get("HOSTED_MODEL_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
        host = httpx.URL(base).host
        if host not in ALLOWED_HOSTS:
            raise ValueError(f"hosted model host {host!r} is not allow-listed")
        self._url = f"{base}/chat/completions"
        self._client = httpx.AsyncClient(transport=transport, timeout=TIMEOUT)

    async def _pace(self) -> None:
        """Space outgoing requests MIN_INTERVAL_S apart (across all concurrent callers)."""
        async with self._send_lock:
            wait = self._last_send + MIN_INTERVAL_S - time.monotonic()
            if wait > 0:
                await self._sleep(wait)
            self._last_send = time.monotonic()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def chat(self, req: LLMRequest) -> LLMResponse:
        key = os.environ.get("HOSTED_MODEL_API_KEY", "")
        attempts: list[LLMAttempt] = []
        if not key:
            return LLMResponse(
                ok=False, attempts=[LLMAttempt(model="-", status="no_key", latency_ms=0)]
            )
        max_tokens = int(os.environ.get("HOSTED_MODEL_MAX_TOKENS", str(req.max_tokens)))
        chain = [m for m in _models() if m not in set(req.exclude_models)]
        if not chain:
            return LLMResponse(
                ok=False, attempts=[LLMAttempt(model="-", status="all_excluded", latency_ms=0)]
            )
        for pass_no in (1, 2):
            for model in chain:
                body: dict[str, object] = {
                    "model": model,
                    "messages": [m.model_dump() for m in req.messages],
                    "max_tokens": max(req.max_tokens, max_tokens),
                    "temperature": req.temperature,
                }
                if req.json_mode:
                    body["response_format"] = {"type": "json_object"}
                t0 = time.monotonic()
                try:
                    await self._pace()
                    r = await self._client.post(
                        self._url,
                        json=body,
                        headers={"Authorization": f"Bearer {key}", "X-Title": "IdeaGen CS4032"},
                    )
                except httpx.TimeoutException:
                    attempts.append(LLMAttempt(model=model, status="timeout", latency_ms=_ms(t0)))
                    continue
                except httpx.HTTPError:
                    attempts.append(LLMAttempt(model=model, status="error", latency_ms=_ms(t0)))
                    continue
                if r.status_code == 429:
                    attempts.append(
                        LLMAttempt(model=model, status="rate_limited", latency_ms=_ms(t0))
                    )
                    continue
                if r.status_code != 200:
                    attempts.append(
                        LLMAttempt(model=model, status=f"http_{r.status_code}", latency_ms=_ms(t0))
                    )
                    continue
                data = r.json()
                content = ((data.get("choices") or [{}])[0].get("message") or {}).get(
                    "content"
                ) or ""
                if not content.strip():
                    attempts.append(LLMAttempt(model=model, status="empty", latency_ms=_ms(t0)))
                    continue
                usage = data.get("usage") or {}
                attempts.append(LLMAttempt(model=model, status="ok", latency_ms=_ms(t0)))
                return LLMResponse(
                    ok=True,
                    model=model,
                    content=content,
                    tokens_in=int(usage.get("prompt_tokens") or 0),
                    tokens_out=int(usage.get("completion_tokens") or 0),
                    cost_usd=float(usage.get("cost") or 0.0),
                    attempts=attempts,
                )
            if pass_no == 1 and any(a.status == "rate_limited" for a in attempts):
                # Free models throttle bursts: wait briefly, then try the chain once more.
                await self._sleep(RETRY_AFTER_S)
                continue
            break
        return LLMResponse(ok=False, attempts=attempts)


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
