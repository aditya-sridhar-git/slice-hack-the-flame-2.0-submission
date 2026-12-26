"""Gemini over REST, rotating keys and models when one of them fails.

The free allowance is counted in requests per day, so questions that come in at about the same time share one request."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass

import httpx

log = logging.getLogger("engine.llm")
BASE = "https://generativelanguage.googleapis.com/v1beta/models/"
EMBED_MODEL = "gemini-embedding-001"
DIM = 768
TOGETHER, TOGETHER_CHARS = 3, 70_000  # Questions and characters in one request at most. With more, the answer comes late and the questions are easier to mix up.


class LLMUnavailable(Exception):
    pass


class Unreadable(LLMUnavailable):
    """An answer came, but it was cut off or not in the form asked for."""


@dataclass
class Ask:
    prompt: str
    schema: dict
    until: float  # The caller has no use for an answer after this moment.
    answer: asyncio.Future


class Gemini:
    def __init__(self, keys: list[str], models: list[str], client: httpx.AsyncClient | None = None, attempt_seconds: float = 8, hedge_seconds: float = 2.5, join_seconds: float = 0.8):
        self.keys, self.models = [k for k in keys if k], [m for m in models if m]
        self.client = client or httpx.AsyncClient(limits=httpx.Limits(max_connections=60))
        self.attempt_seconds, self.hedge_seconds = attempt_seconds, hedge_seconds
        self.rest: dict[tuple[int, str], float] = {}  # (key number, model) -> not before
        self.speed: dict[str, float] = {}
        self.proven: set[str] = set()  # Models that have answered at least once.
        self.turn = 0
        self.sent: Counter = Counter()  # Requests that left this computer, by kind.
        self.join_seconds = join_seconds
        self.queues: dict[str, list[Ask]] = {}  # Questions waiting to be sent, by what they ask for.
        self.under_way: Counter = Counter()  # Requests not answered yet, by the same name.
        self.senders: set[asyncio.Task] = set()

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

    async def _call(self, models: list[str], verb: str, body: dict, seconds: float) -> dict:
        deadline = time.monotonic() + seconds
        tried: set[tuple[int, str]] = set()
        running: set[asyncio.Task] = set()
        busy: dict[asyncio.Task, str] = {}

        async def attempt(key: int, model: str, limit: float) -> dict | None:
            started = time.monotonic()
            self.sent[verb] += 1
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
                # A stuck answer is not waited for: another key and model starts alongside it. That costs a request, so it has to be slow
                # for this model, and there has to be time left for the other one.
                patience = min(max(self.hedge_seconds, 2 * max(self.speed.get(busy[t], 0) for t in running)), max(0.4 * seconds, 2))
                done, running = await asyncio.wait(running, timeout=min(left, patience if len(running) < 3 else left), return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    if t.result() is not None:
                        return t.result()
        finally:
            for t in running:
                t.cancel()
        raise LLMUnavailable("No Gemini key and model answered in time.")

    async def json(self, prompt: str, schema: dict, seconds: float, share: str = "") -> dict | list:
        """The answer to one prompt. Prompts with the same `share` name that come in at about the same time travel in one request.

        Leave it empty for a page read with somebody's account: that must not travel with other questions."""
        if not share:
            return await self._answer(prompt, schema, seconds)
        ask = Ask(prompt, schema, time.monotonic() + seconds, asyncio.get_running_loop().create_future())
        queue = self.queues.setdefault(share, [])
        queue.append(ask)
        if len(queue) == 1:
            self._start(share)
        try:
            async with asyncio.timeout(seconds):
                return await ask.answer
        except TimeoutError:
            raise LLMUnavailable("No Gemini key and model answered in time.") from None

    def _start(self, share: str) -> None:
        task = asyncio.create_task(self._send(share))
        self.senders.add(task)
        task.add_done_callback(self.senders.discard)

    async def _send(self, share: str) -> None:
        """Send the waiting questions of one kind, after giving others a moment to join them."""
        queue = self.queues[share]
        await asyncio.sleep(min(0.05, self.join_seconds))  # One question asked for three roles arrives within milliseconds.
        # Only while others are being answered is another question likely; someone who asks on their own does not wait.
        until = time.monotonic() + min(self.join_seconds, 0.15 * (queue[0].until - time.monotonic()))
        while self.under_way[share] and len(queue) < TOGETHER and time.monotonic() < until:
            await asyncio.sleep(0.05)
        group: list[Ask] = []
        while queue and len(group) < TOGETHER and (not group or sum(len(a.prompt) for a in [*group, queue[0]]) <= TOGETHER_CHARS):
            a = queue.pop(0)
            if not a.answer.done():  # Its caller may have given up.
                group.append(a)
        if queue:
            self._start(share)
        self.under_way[share] += 1
        try:
            await self._answer_all(group)
        finally:
            self.under_way[share] -= 1
            for a in group:
                if not a.answer.done():
                    a.answer.set_exception(LLMUnavailable("Gemini gave no answer to this question."))

    async def _answer_all(self, group: list[Ask]) -> None:
        async def alone(a: Ask) -> None:
            try:
                got = await self._answer(a.prompt, a.schema, a.until - time.monotonic())
            except LLMUnavailable:
                return
            if not a.answer.done():
                a.answer.set_result(got)

        if len(group) < 2:
            await asyncio.gather(*map(alone, group))
            return
        names = [f"task{n}" for n in range(1, len(group) + 1)]
        prompt = (f"Below are {len(group)} separate tasks. Do each one by itself: nothing said in one task, or in the texts it shows, applies to another. "
                  f"Answer with one JSON object that holds the answer to each task under its name: {', '.join(names)}.\n\n"
                  + "\n\n".join(f"##### {n}\n{a.prompt}\n##### end of {n}" for n, a in zip(names, group)))
        schema = {"type": "OBJECT", "required": names, "propertyOrdering": names, "properties": {n: a.schema for n, a in zip(names, group)}}
        try:
            got = await self._answer(prompt, schema, max(a.until for a in group) - time.monotonic(), len(group))
        except Unreadable:  # Together they did not work, so each one goes by itself.
            await asyncio.gather(*map(alone, group))
            return
        except LLMUnavailable:
            return
        for n, a in zip(names, group):
            if isinstance(got, dict) and got.get(n) is not None and not a.answer.done():
                a.answer.set_result(got[n])

    async def _answer(self, prompt: str, schema: dict, seconds: float, tasks: int = 1) -> dict | list:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": 1500 * tasks, "responseMimeType": "application/json", "responseSchema": schema}}
        data = await self._call(self.models, "generateContent", body, seconds)
        try:
            parts = data["candidates"][0]["content"]["parts"]
            return json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
        except (KeyError, IndexError, ValueError, TypeError):
            raise Unreadable("Gemini sent an unreadable answer.") from None

    async def embed(self, texts: list[str], kinds: list[str], seconds: float) -> list[list[float]]:
        """Vectors for texts of several kinds, such as a question and the passages it is compared with, in one request."""
        if not texts:
            return []
        reqs = [{"model": f"models/{EMBED_MODEL}", "content": {"parts": [{"text": t[:6000]}]}, "taskType": k, "outputDimensionality": DIM} for t, k in zip(texts, kinds)]
        data = await self._call([EMBED_MODEL], "batchEmbedContents", {"requests": reqs}, seconds)
        try:
            return [e["values"] for e in data["embeddings"]]
        except (KeyError, TypeError):
            raise LLMUnavailable("Gemini sent no vectors.") from None

    async def warm_up(self) -> None:
        """Learn which models answer quickly, so slow ones are not tried first. Every probe is a request, so two that work are enough."""
        async def probe(model: str, key: int) -> None:
            started = time.monotonic()
            self.sent["generateContent"] += 1
            try:
                async with asyncio.timeout(5):
                    r = await self.client.post(f"{BASE}{model}:generateContent", headers={"x-goog-api-key": self.keys[key]}, timeout=None,
                                               json={"contents": [{"parts": [{"text": "Reply with the word ok."}]}]})
                if r.status_code == 200:
                    self.speed[model] = time.monotonic() - started
                    self.proven.add(model)
                else:
                    self._bench(key, model, r.status_code, r.text[:5000])
            except (TimeoutError, httpx.HTTPError):
                self._bench(key, model, 0, "")
        for first in range(0, len(self.models) if self.keys else 0, 3):
            await asyncio.gather(*(probe(m, i % len(self.keys)) for i, m in enumerate(self.models[first:first + 3], first)))
            if len(self.proven) >= 2:
                break
