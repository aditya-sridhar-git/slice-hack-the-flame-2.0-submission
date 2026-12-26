"""Gemini over REST, rotating keys and models when one of them fails."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time

import httpx

log = logging.getLogger("engine.llm")
BASE = "https://generativelanguage.googleapis.com/v1beta/models/"
EMBED_MODEL = "gemini-embedding-001"
DIM = 768


class LLMUnavailable(Exception):
    pass


class Gemini:
    def __init__(self, keys: list[str], models: list[str], client: httpx.AsyncClient | None = None, attempt_seconds: float = 8, hedge_seconds: float = 1.8):
        self.keys, self.models = [k for k in keys if k], [m for m in models if m]
        self.client = client or httpx.AsyncClient(limits=httpx.Limits(max_connections=60))
        self.attempt_seconds, self.hedge_seconds = attempt_seconds, hedge_seconds
        self.rest: dict[tuple[int, str], float] = {}  # (key number, model) -> not before
        self.speed: dict[str, float] = {}
        self.turn = 0

    def _combos(self, models: list[str]) -> list[tuple[int, str]]:
        now, n = time.monotonic(), len(self.keys)
        self.turn += 1
        order = sorted(models, key=lambda m: self.speed.get(m, 5))
        return [(k, m) for m in order for k in ((self.turn + i) % n for i in range(n))
                if self.rest.get((k, m), 0) <= now and self.rest.get((k, "*"), 0) <= now]

    def _bench(self, key: int, model: str, status: int, message: str) -> None:
        now = time.monotonic()
        if status in (401, 403) or (status == 400 and "api key" in message.lower()):
            self.rest[(key, "*")] = float("inf")
        elif status == 429:
            # Google says how long to wait: seconds for the limit per minute, hours for a used-up daily allowance.
            wait = re.search(r'"retryDelay":\s*"(\d+)', message)
            self.rest[(key, model)] = now + (int(wait[1]) + 1 if wait else 45)
        elif status == 404:  # Unknown model: the same on every key.
            for k in range(len(self.keys)):
                self.rest[(k, model)] = float("inf")
        else:  # Overloaded or hanging. Rest this pair only and prefer other models for a while.
            self.rest[(key, model)] = now + (5 if status == 503 else 20)  # An overloaded model often answers again seconds later.
            self.speed[model] = self.speed.get(model, 4) + 4
        log.warning("Gemini key %d with %s failed (%s); resting it %.0f s", key + 1, model, status or "timeout", self.rest.get((key, model), now) - now)

    async def _call(self, models: list[str], verb: str, body: dict, seconds: float) -> dict:
        deadline = time.monotonic() + seconds
        tried: set[tuple[int, str]] = set()
        running: set[asyncio.Task] = set()
        busy: dict[asyncio.Task, str] = {}

        async def attempt(key: int, model: str, limit: float) -> dict | None:
            started = time.monotonic()
            try:
                async with asyncio.timeout(limit):
                    r = await self.client.post(f"{BASE}{model}:{verb}", headers={"x-goog-api-key": self.keys[key]}, json=body, timeout=None)
            except (TimeoutError, httpx.HTTPError):
                if limit >= self.attempt_seconds:  # Only blame the model if it had a full attempt.
                    self._bench(key, model, 0, "")
                self.speed[model] = max(self.speed.get(model, 0), time.monotonic() - started)
                return None
            except asyncio.CancelledError:  # Another model was faster: remember how long this one had already taken.
                self.speed[model] = max(self.speed.get(model, 0), time.monotonic() - started)
                raise
            if r.status_code == 200:
                took = time.monotonic() - started
                self.speed[model] = 0.7 * self.speed.get(model, took) + 0.3 * took
                return r.json()
            self._bench(key, model, r.status_code, r.text[:5000])
            return None

        try:
            while self.keys:
                left = deadline - time.monotonic()
                # When a model hangs it hangs on every key, so what starts beside it is another model.
                waiting_on = [busy[t] for t in running]
                combo = next((c for c in self._combos(models) if c not in tried and c[1] not in waiting_on), None) if len(running) < 3 else None
                if left < 0.2:
                    break
                if combo is None and not running:
                    # Every key is resting. If one is back soon enough to still answer, wait for it instead of giving up.
                    back = min((max(self.rest.get((k, m), 0), self.rest.get((k, "*"), 0)) for m in models for k in range(len(self.keys))), default=float("inf"))
                    pause = max(0.05, back - time.monotonic())
                    if pause > left - 1:
                        break
                    await asyncio.sleep(pause)
                    tried.clear()
                    continue
                if combo:
                    tried.add(combo)
                    task = asyncio.create_task(attempt(*combo, min(left, self.attempt_seconds)))
                    busy[task] = combo[1]
                    running.add(task)
                # A slow answer is not waited for: another key and model starts alongside it.
                done, running = await asyncio.wait(running, timeout=min(left, self.hedge_seconds if len(running) < 3 else left), return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    if t.result() is not None:
                        return t.result()
        finally:
            for t in running:
                t.cancel()
        raise LLMUnavailable("No Gemini key and model answered in time.")

    async def json(self, prompt: str, schema: dict, seconds: float) -> dict | list:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": 1500, "responseMimeType": "application/json", "responseSchema": schema}}
        data = await self._call(self.models, "generateContent", body, seconds)
        try:
            parts = data["candidates"][0]["content"]["parts"]
            return json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
        except (KeyError, IndexError, ValueError, TypeError):
            raise LLMUnavailable("Gemini sent an unreadable answer.") from None

    async def embed(self, texts: list[str], kinds: list[str], seconds: float) -> list[list[float]]:
        if not texts:
            return []
        reqs = [{"model": f"models/{EMBED_MODEL}", "content": {"parts": [{"text": t[:6000]}]}, "taskType": kind, "outputDimensionality": DIM} for t, kind in zip(texts, kinds)]
        data = await self._call([EMBED_MODEL], "batchEmbedContents", {"requests": reqs}, seconds)
        try:
            return [e["values"] for e in data["embeddings"]]
        except (KeyError, TypeError):
            raise LLMUnavailable("Gemini sent no vectors.") from None

    async def warm_up(self) -> None:
        """Learn which models answer quickly, so slow ones are not tried first."""
        async def probe(model: str, key: int) -> None:
            started = time.monotonic()
            try:
                async with asyncio.timeout(8):
                    r = await self.client.post(f"{BASE}{model}:generateContent", headers={"x-goog-api-key": self.keys[key]}, timeout=None,
                                               json={"contents": [{"parts": [{"text": "Reply with the word ok."}]}]})
                if r.status_code == 200:
                    self.speed[model] = time.monotonic() - started
                else:
                    self._bench(key, model, r.status_code, r.text[:5000])
            except (TimeoutError, httpx.HTTPError):
                self._bench(key, model, 0, "")
        if self.keys:
            await asyncio.gather(*(probe(m, i % len(self.keys)) for i, m in enumerate(self.models)))
