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
        self.proven: set[str] = set()  # Models that have answered at least once.
        self.turn = 0

    def _combos(self, models: list[str]) -> list[tuple[int, str]]:
        now, n = time.monotonic(), len(self.keys)
        self.turn += 1
        # A model that never answered, because it hangs or is used up, comes last: trying it costs time.
        order = sorted(models, key=lambda m: (m not in self.proven, self.speed.get(m, 5)))
        return [(k, m) for m in order for k in ((self.turn + i) % n for i in range(n))
                if self.rest.get((k, m), 0) <= now and self.rest.get((k, "*"), 0) <= now]

    def _bench(self, key: int, model: str, status: int, message: str) -> None:
        now = time.monotonic()
        if status in (401, 403) or (status == 400 and "api key" in message.lower()):
            self.rest[(key, "*")] = float("inf")
        elif status == 429:
            # A used-up daily allowance stays used up: Google says how long, so the key is not tried again before then.
            # A per-minute limit often frees up within seconds, so there the short wait counts too.
            wait = re.search(r'"retryDelay":\s*"(\d+)', message)
            self.rest[(key, model)] = now + (max(45, int(wait[1])) if wait and "PerDay" in message else min(45, int(wait[1]) + 1) if wait else 45)
        elif status == 404:  # Unknown model: the same on every key.
            for k in range(len(self.keys)):
                self.rest[(k, model)] = float("inf")
        else:  # Overloaded or hanging. Rest this pair only and prefer other models for a while.
            self.rest[(key, model)] = now + 20
            self.speed[model] = self.speed.get(model, 4) + 4
        log.warning("Gemini key %d with %s failed (%s); moving on", key + 1, model, status or "timeout")

    async def _call(self, models: list[str], verb: str, body: dict, seconds: float, at_once: int = 1) -> dict:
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
                self.proven.add(model)
                self.speed[model] = 0.7 * self.speed.get(model, took) + 0.3 * took
                return r.json()
            self._bench(key, model, r.status_code, r.text[:5000])
            return None

        try:
            while self.keys:
                left = deadline - time.monotonic()
                # When a model hangs it hangs on every key, so what starts beside it is another model, if there is one.
                waiting_on = {busy[t] for t in running}
                free = [c for c in self._combos(models) if c not in tried] if len(running) < 3 else []
                combo = next((c for c in free if c[1] not in waiting_on), free[0] if free else None)
                if left < 0.2 or (combo is None and not running):
                    break
                if combo:
                    tried.add(combo)
                    task = asyncio.create_task(attempt(*combo, min(left, self.attempt_seconds)))
                    busy[task] = combo[1]
                    running.add(task)
                # A slow answer is not waited for: another key and model starts alongside it.
                done, running = await asyncio.wait(running, timeout=0 if combo and len(running) < at_once else min(left, self.hedge_seconds if len(running) < 3 else left), return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    if t.result() is not None:
                        return t.result()
        finally:
            for t in running:
                t.cancel()
        raise LLMUnavailable("No Gemini key and model answered in time.")

    async def json(self, prompt: str, schema: dict, seconds: float, at_once: int = 1) -> dict | list:
        """`at_once` models are asked together and the first answer counts: for a step that everything after it depends on."""
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": 1500, "responseMimeType": "application/json", "responseSchema": schema}}
        data = await self._call(self.models, "generateContent", body, seconds, at_once)
        try:
            parts = data["candidates"][0]["content"]["parts"]
            return json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
        except (KeyError, IndexError, ValueError, TypeError):
            raise LLMUnavailable("Gemini sent an unreadable answer.") from None

    async def embed(self, texts: list[str], kind: str, seconds: float) -> list[list[float]]:
        if not texts:
            return []
        reqs = [{"model": f"models/{EMBED_MODEL}", "content": {"parts": [{"text": t[:6000]}]}, "taskType": kind, "outputDimensionality": DIM} for t in texts]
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
                    self.proven.add(model)
                else:
                    self._bench(key, model, r.status_code, r.text[:5000])
            except (TimeoutError, httpx.HTTPError):
                self._bench(key, model, 0, "")
        if self.keys:
            await asyncio.gather(*(probe(m, i % len(self.keys)) for i, m in enumerate(self.models)))
