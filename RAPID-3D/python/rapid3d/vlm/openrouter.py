"""Async OpenRouter client, with the request body of E0 (E0/scripts/run_e0.py): one pinned
provider without fallbacks, reasoning effort, temperature 0, usage (tokens, cost) included.
The key comes from the environment variable OPENROUTER_API_KEY."""

from __future__ import annotations

import base64
import json
import os
import time

import aiohttp

from .models import ModelSpec

URL = "https://openrouter.ai/api/v1/chat/completions"


class FatalModelError(RuntimeError):
    """An error that will not go away by calling again (no key, no credit, unknown model)."""


def png_part(png: bytes) -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}


class OpenRouter:
    def __init__(self, spec: ModelSpec, timeout_s: float = 30, key: str | None = None):
        self.spec = spec
        self.timeout_s = timeout_s
        self.key = key or os.environ.get("OPENROUTER_API_KEY")
        if not self.key:
            raise FatalModelError("OPENROUTER_API_KEY is not set in the environment of the server")
        self._session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> OpenRouter:
        self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=self.timeout_s))
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._session:
            await self._session.close()

    async def complete(self, messages: list[dict]) -> dict:
        """One call. Returns {ok, latency_s, answer, tokens, cost_usd, ...} or {ok: False, error}."""
        s = self.spec
        body = {
            "model": s.model, "messages": messages, "temperature": s.temperature, "max_tokens": s.max_tokens,
            "reasoning": {"effort": s.reasoning},
            "provider": {"only": [s.provider], "allow_fallbacks": False},
            "usage": {"include": True},
        }
        headers = {"Authorization": f"Bearer {self.key}", "X-Title": "RAPID-3D"}
        assert self._session is not None, "use `async with OpenRouter(...)`"
        t0 = time.perf_counter()
        try:
            async with self._session.post(URL, json=body, headers=headers) as r:
                status = r.status
                data = await r.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, json.JSONDecodeError) as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}", "latency_s": time.perf_counter() - t0}
        latency = time.perf_counter() - t0
        if status in (401, 402, 403):
            raise FatalModelError(f"OpenRouter HTTP {status}: {json.dumps(data)[:300]}")
        if status != 200 or not isinstance(data, dict) or "error" in data or not data.get("choices"):
            err = data.get("error", data) if isinstance(data, dict) else data
            return {"ok": False, "error": f"HTTP {status}: {json.dumps(err)[:300]}", "latency_s": latency}
        msg = data["choices"][0].get("message") or {}
        usage = data.get("usage") or {}
        return {
            "ok": True, "latency_s": latency, "answer": msg.get("content") or "",
            "finish_reason": data["choices"][0].get("finish_reason"),
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
            "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            "cost_usd": usage.get("cost"), "provider_used": data.get("provider"), "generation_id": data.get("id"),
        }
