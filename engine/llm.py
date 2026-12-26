"""Gemini over REST, rotating keys and models when one of them fails."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import re
import time
from collections import OrderedDict

import httpx

log = logging.getLogger("engine.llm")
BASE = "https://generativelanguage.googleapis.com/v1beta/models/"
EMBED_MODEL = "gemini-embedding-001"
DIM = 768
GATHER_SECONDS = 0.12  # Small questions that arrive this close together travel in one request.
GATHER_MAX = 6  # questions
EMBED_MAX = 100  # texts in one request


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
        self.used: dict[tuple[int, str], float] = {}  # (key number, model) -> last use
        self.sent = 0  # Requests made, to keep an eye on the allowance.
        self.waiting: dict[str, list[tuple]] = {}  # Questions about to leave together.
        self.leaving: set[asyncio.Task] = set()
        self.answers: OrderedDict[str, asyncio.Future] = OrderedDict()  # The same question is never sent twice.

    def _combos(self, models: list[str]) -> list[tuple[int, str]]:
        now = time.monotonic()
        # A model that never answered, because it is used up or overloaded, is only a last resort: trying it costs a request and time.
        order = sorted(models, key=lambda m: (m not in self.proven, self.speed.get(m, 5)))
        # The key that has rested longest goes first, so that no key reaches its limit per minute before the others.
        return [(k, m) for m in order for k in sorted(range(len(self.keys)), key=lambda k: self.used.get((k, m), 0))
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
            started = self.used[(key, model)] = time.monotonic()
            self.sent += 1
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
                # When a model hangs it hangs on every key, so what starts beside it is another model.
                waiting_on = [busy[t] for t in running]
                # Only if no other model is known to work, the same one on another key.
                free = [c for c in self._combos(models) if c not in tried] if len(running) < 3 else []
                combo = min(free, key=lambda c: (c[1] in waiting_on and c[1] not in self.proven, c[1] not in self.proven, c[1] in waiting_on), default=None)
                if combo and combo[1] in waiting_on and combo[1] not in self.proven:
                    combo = None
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
                # Slow is measured against that model's own usual time, or every long question would be sent twice.
                usual = max((self.speed.get(busy[t], 0) for t in running), default=0)
                patience = min(max(self.hedge_seconds, 2 * usual), 2.5 * self.hedge_seconds)
                done, running = await asyncio.wait(running, timeout=min(left, patience if len(running) < 3 else left), return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    if t.result() is not None:
                        return t.result()
        finally:
            for t in running:
                t.cancel()
        raise LLMUnavailable("No Gemini key and model answered in time.")

    async def json(self, prompt: str, schema: dict, seconds: float, together: bool = False) -> dict | list:
        """The answer to one question. With `together`, small questions of the same kind that arrive at the same moment share a request."""
        key = hashlib.sha256((prompt + json.dumps(schema)).encode("utf-8", "replace")).hexdigest()
        future = self.answers.get(key)
        if future is None or (future.done() and (future.cancelled() or future.exception())):
            future = asyncio.ensure_future(self._together(prompt, schema, seconds) if together else self._ask(prompt, schema, seconds))
            future.add_done_callback(lambda f: f.cancelled() or f.exception())
            self.answers[key] = future
            while len(self.answers) > 1000:
                self.answers.popitem(last=False)
        try:
            async with asyncio.timeout(seconds + 0.5):
                return copy.deepcopy(await asyncio.shield(future))
        except TimeoutError:
            raise LLMUnavailable("No answer in time.") from None

    async def _together(self, prompt: str, schema: dict, seconds: float) -> dict | list:
        kind, mine = json.dumps(schema), asyncio.get_running_loop().create_future()
        group = self.waiting.setdefault(kind, [])
        group.append((prompt, time.monotonic() + seconds, mine))
        if len(group) == 1:
            await asyncio.sleep(GATHER_SECONDS)
        elif len(group) < GATHER_MAX:
            return await self._own(mine, prompt, schema, seconds)
        if self.waiting.get(kind) is not group:  # The group filled up and has already left.
            return await self._own(mine, prompt, schema, seconds)
        del self.waiting[kind]
        if len(group) == 1:
            return await self._ask(prompt, schema, seconds - GATHER_SECONDS)
        many = {"type": "OBJECT", "required": ["answers"], "properties": {"answers": {"type": "ARRAY", "items": {
            "type": "OBJECT", "required": ["task", "answer"], "propertyOrdering": ["task", "answer"], "properties": {"task": {"type": "INTEGER"}, "answer": schema}}}}}
        text = (f"Below are {len(group)} separate tasks from different people. Do each one by itself: nothing in one task says anything about another. "
                "Return one answer per task, with its task number.\n\n" + "\n\n".join(f"=== TASK {i} ===\n{p}\n=== END OF TASK {i} ===" for i, (p, _, _) in enumerate(group, 1)))
        found: dict = {}
        try:
            data = await self._ask(text, many, max(0.3, min(end for _, end, _ in group) - time.monotonic()), 700 * len(group) + 800)
            found = {a["task"]: a["answer"] for a in data["answers"]}
        except (LLMUnavailable, KeyError, TypeError):
            pass
        finally:
            for i, (_, _, f) in enumerate(group, 1):
                if not f.done():
                    f.set_result(found.get(i))
        return await self._own(mine, prompt, schema, seconds, bool(found))

    async def _own(self, mine: asyncio.Future, prompt: str, schema: dict, seconds: float, retry: bool = True) -> dict | list:
        started = time.monotonic()
        got = await mine
        left = seconds - (time.monotonic() - started)
        if got is None and retry and left > 1.5:  # Left out of a shared answer: ask alone.
            return await self._ask(prompt, schema, left)
        if got is None:
            raise LLMUnavailable("No answer in the shared request.")
        return got

    async def _ask(self, prompt: str, schema: dict, seconds: float, most: int = 1500) -> dict | list:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": most, "responseMimeType": "application/json", "responseSchema": schema}}
        data = await self._call(self.models, "generateContent", body, seconds)
        try:
            parts = data["candidates"][0]["content"]["parts"]
            return json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
        except (KeyError, IndexError, ValueError, TypeError):
            raise LLMUnavailable("Gemini sent an unreadable answer.") from None

    async def embed(self, texts: list[str], kinds: list[str], seconds: float) -> list[list[float]]:
        """Vectors for texts. Calls that arrive at the same moment share one request."""
        if not texts:
            return []
        mine = asyncio.get_running_loop().create_future()
        group = self.waiting.get("embed")
        if group is None or sum(len(t) for t, *_ in group) + len(texts) > EMBED_MAX:
            group = self.waiting["embed"] = []
        group.append((texts, kinds, time.monotonic() + seconds, mine))
        if len(group) == 1:  # In a task of its own: the call that started it may be cancelled while others wait for it.
            self.leaving.add(task := asyncio.create_task(self._send_embed(group)))
            task.add_done_callback(self.leaving.discard)
        try:
            async with asyncio.timeout(seconds + 0.5):
                return await mine
        except TimeoutError:
            raise LLMUnavailable("No vectors in time.") from None

    async def _send_embed(self, group: list[tuple]) -> None:
        await asyncio.sleep(GATHER_SECONDS)
        if self.waiting.get("embed") is group:
            del self.waiting["embed"]
        try:
            found = await self._embed([t for g in group for t in g[0]], [k for g in group for k in g[1]], max(0.3, min(g[2] for g in group) - time.monotonic()))
            at = 0
            for part, _, _, f in group:
                if not f.done():
                    f.set_result(found[at:at + len(part)])
                at += len(part)
        except LLMUnavailable as e:
            for *_, f in group:
                if not f.done():
                    f.set_exception(LLMUnavailable(str(e)))
        finally:
            for *_, f in group:
                if not f.done():
                    f.set_exception(LLMUnavailable("The shared request was stopped."))
                f.add_done_callback(lambda f: f.cancelled() or f.exception())  # Its caller may have left already.

    async def _embed(self, texts: list[str], kinds: list[str], seconds: float) -> list[list[float]]:
        reqs = [{"model": f"models/{EMBED_MODEL}", "content": {"parts": [{"text": t[:6000]}]}, "taskType": kind, "outputDimensionality": DIM} for t, kind in zip(texts, kinds)]
        data = await self._call([EMBED_MODEL], "batchEmbedContents", {"requests": reqs}, seconds)
        try:
            return [e["values"] for e in data["embeddings"]]
        except (KeyError, TypeError):
            raise LLMUnavailable("Gemini sent no vectors.") from None

    async def warm_up(self) -> None:
        """Learn which models answer quickly, so slow ones are not tried first."""
        async def probe(model: str, key: int, tries: int = 3) -> None:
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
                    if r.status_code != 404 and tries > 1 and len(self.keys) > 1:  # That key may be the problem, not the model.
                        await probe(model, (key + 1) % len(self.keys), tries - 1)
            except (TimeoutError, httpx.HTTPError):
                self._bench(key, model, 0, "")
        if self.keys:
            await asyncio.gather(*(probe(m, i % len(self.keys)) for i, m in enumerate(self.models)))
