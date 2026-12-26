"""HTTP entry point: POST /find, /inspect and /open on 127.0.0.1."""
from __future__ import annotations

import os
import argparse
import asyncio
import json
import logging
import time
from concurrent.futures import Executor, ProcessPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from dotenv import dotenv_values
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .contracts import LIMITS, EngineError, FindRequest, InspectRequest, OpenRequest
from .fetch import Fetched, Fetcher
from .llm import Gemini
from .search import Tavily
from .service import Engine, build_doc

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("engine.api")


def build_engine(workers: Executor | None = None) -> Engine:
    file = ROOT / ".env"  # A host such as Vercel has no such file and sets environment variables instead.
    env = {k.strip(): (v or "").strip() for k, v in (dotenv_values(file) if file.exists() else os.environ).items()}
    keys = [v for k, v in env.items() if k.startswith("GEMINI_API_KEY")]
    models = [m.strip() for m in env.get("GEMINI_MODELS", "").split(",")]
    tavily = Tavily(env["TAVILY_API_KEY"]) if env.get("TAVILY_API_KEY") else None
    return Engine(Fetcher(contact=env.get("BOT_CONTACT", "")), tavily, Gemini(keys, models) if any(keys) else None, workers)


def fail(code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message[:300]}})


def create_app(engine: Engine | None = None, trace_file: Path | None = None, wait: bool = True) -> FastAPI:
    """`wait=False` takes questions while the engine still warms up, for a host that starts it when a visitor arrives."""
    engine = engine or build_engine()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        ready = asyncio.create_task(engine.prepare()) if isinstance(engine.llm, Gemini) else None
        if ready and wait:  # The port opens after this, so the first call already knows the fast models.
            await ready
        yield
        if ready:
            ready.cancel()

    app = FastAPI(title="Slice", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["POST"], allow_headers=["content-type"])

    async def run(path: str, req, action, seconds: float) -> JSONResponse:
        started = time.monotonic()
        try:
            async with asyncio.timeout(seconds):
                body = await action(req)
        except EngineError as e:
            body = {"error": {"code": e.code, "message": e.message[:300]}}
        except TimeoutError:
            body = {"error": {"code": "internal", "message": "This took too long."}}
        except Exception as e:
            log.exception("%s failed", path)
            body = {"error": {"code": "internal", "message": f"Unexpected {type(e).__name__}."}}
        while len(json.dumps(body, ensure_ascii=False).encode()) > LIMITS[path]:
            items = body.get("results") or body.get("outline")
            if not items:
                body = {"error": {"code": "internal", "message": "The reply was too large."}}
                break
            items.pop()
        if trace_file:
            seen = req.model_dump(exclude={"account"}) | {"has_account": req.account is not None}
            line = {"at": time.strftime("%H:%M:%S"), "path": path, "ms": round((time.monotonic() - started) * 1000), "request": seen, "reply": body, "trace": engine.trace[:]}
            engine.trace.clear()
            with trace_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
        return JSONResponse(body)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, e: RequestValidationError):
        # Name the field only: the default message echoes the input, which may hold a password.
        where = ".".join(str(x) for x in e.errors()[0]["loc"][1:]) or "body"
        return fail("unsupported", f"Invalid request: check {where}.")

    @app.post("/find")
    async def find(req: FindRequest):
        return await run("/find", req, engine.find, 19)

    @app.post("/inspect")
    async def inspect(req: InspectRequest):
        return await run("/inspect", req, engine.inspect, 19)

    @app.post("/open")
    async def open_(req: OpenRequest):
        return await run("/open", req, engine.open, 19)

    return app


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--trace", type=Path, help="append requests and replies to this file, without credentials")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if a.trace:
        a.trace.parent.mkdir(parents=True, exist_ok=True)
    size = max(2, min(8, (os.cpu_count() or 4) // 2))
    workers = ProcessPoolExecutor(size)
    for f in [workers.submit(build_doc, Fetched("http://x/", 200, "text/html", "<p>warm</p>")) for _ in range(size * 2)]:
        f.result()
    uvicorn.run(create_app(build_engine(workers), a.trace), host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
