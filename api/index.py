"""The engine on Vercel: the same three calls as `python -m engine.api`, with a limit per visitor because every question uses our own search and Gemini allowance."""
import sqlite3
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import Request
from pydantic import BaseModel

from engine.api import build_engine, create_app, fail
from engine.rank import _db

LIMITS = {"/find": 10, "/inspect": 40, "/open": 60, "/size": 60}  # Calls a minute for one visitor.

engine = build_engine()
app = create_app(engine, wait=False)
recent: dict[tuple[str, str], deque[float]] = defaultdict(deque)


@app.middleware("http")
async def limit(request: Request, call_next):
    if (most := LIMITS.get(request.url.path)) and request.method == "POST":
        now = time.monotonic()
        if len(recent) > 5000:
            for old in [k for k, times in recent.items() if times[-1] < now - 60]:
                del recent[old]
        # Vercel sets this header itself, so a visitor cannot pretend to be somebody else.
        times = recent[(request.headers.get("x-real-ip") or (request.client.host if request.client else ""), request.url.path)]
        while times and times[0] < now - 60:
            times.popleft()
        if len(times) >= most:
            return fail("blocked", "Too many requests from your address. Wait a minute and try again.")
        times.append(now)
    return await call_next(request)


class Page(BaseModel):
    url: str


@app.post("/size")
async def size(page: Page) -> dict:
    """How long a whole page is, so the site can compare it with the slice. Only looks at pages already read."""
    doc = engine.docs.get(engine._key(page.url, None))
    return {"tokens": sum(s.tokens for s in doc.slices) if doc else None}


@app.get("/health")
def health() -> dict:
    """What a new deployment is missing, without showing any key."""
    def works(sql: str, vectors: bool = False) -> bool:
        try:
            _db(vectors).execute(sql)
            return True
        except (AttributeError, sqlite3.Error):
            return False
    return {"ok": True, "search": engine.tavily is not None, "gemini_keys": len(engine.llm.keys) if engine.llm else 0, "gemini_models": len(engine.llm.models) if engine.llm else 0,
            "keyword_index": works("create virtual table k using fts5(body)"), "vector_index": works("select vec_version()", vectors=True)}
