"""The engine as it runs on Vercel: keys in environment variables, no worker processes, and visitors we do not know."""
import asyncio
import importlib.util
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import engine.api as api
from engine import rank
from engine.contracts import CONTRACT

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def no_env_file(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ROOT", tmp_path)
    for name in ("GEMINI_API_KEY_1", "GEMINI_API_KEY_2", "GEMINI_MODELS", "TAVILY_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def web():
    spec = importlib.util.spec_from_file_location("web", ROOT / "api" / "index.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_keys_come_from_the_environment_when_there_is_no_env_file(no_env_file, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY_1", "one")
    monkeypatch.setenv("GEMINI_API_KEY_2", "two")
    monkeypatch.setenv("GEMINI_MODELS", "fast, slow")
    monkeypatch.setenv("TAVILY_API_KEY", "t")
    e = api.build_engine()
    assert sorted(e.llm.keys) == ["one", "two"] and e.llm.models == ["fast", "slow"] and e.tavily


def test_an_env_file_is_used_alone(no_env_file, monkeypatch):
    (no_env_file / ".env").write_text("GEMINI_API_KEY_1=file\nGEMINI_MODELS=m\n")
    monkeypatch.setenv("GEMINI_API_KEY_2", "from the computer")
    assert api.build_engine().llm.keys == ["file"]


def test_vectors_still_rank_when_sqlite_cannot_load_extensions(monkeypatch):
    vectors = {3: [0.0, 1.0], 5: [1.0, 0.1], 7: [0.6, 0.6], 9: [0.0, 0.0]}
    usual = rank.vector_rank([1.0, 0.0], {k: v for k, v in vectors.items() if k != 9})

    def refuse(_):
        raise sqlite3.OperationalError("not authorized")
    monkeypatch.setattr(rank.sqlite_vec, "load", refuse)
    assert usual == [5, 7, 3]
    assert rank.vector_rank([1.0, 0.0], vectors)[:3] == usual
    assert rank.keyword_rank("red fox", ["a blue whale", "the red fox"]) == [1]


def test_the_site_answers_before_the_warm_up_is_over(no_env_file, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY_1", "one")
    monkeypatch.setenv("GEMINI_MODELS", "m")
    started = []

    async def slow(self):
        started.append(True)
        await asyncio.sleep(30)
    monkeypatch.setattr(api.Engine, "prepare", slow)
    with TestClient(web().app) as client:
        got = client.get("/health").json()
    assert started and got == {"ok": True, "search": False, "gemini_keys": 1, "gemini_models": 1, "keyword_index": True, "vector_index": True}
    assert "one" not in str(got)


def test_a_visitor_who_asks_too_often_is_told_to_wait(no_env_file, monkeypatch):
    module = web()
    calls = []

    async def find(self, req):
        calls.append(req.query)
        return {"results": []}
    monkeypatch.setattr(api.Engine, "find", find)
    module = web()
    ask = lambda who: client.post("/find", json={"contract": CONTRACT, "query": "q"}, headers={"x-real-ip": who}).json()
    with TestClient(module.app) as client:
        got = [ask("1.1.1.1") for _ in range(module.LIMITS["/find"] + 1)]
        other = ask("2.2.2.2")
    assert got[-2] == {"results": []} and got[-1]["error"]["code"] == "blocked" and "minute" in got[-1]["error"]["message"]
    assert other == {"results": []} and len(calls) == module.LIMITS["/find"] + 1


def test_the_site_can_ask_how_long_a_page_it_read_is(no_env_file):
    from engine.fetch import Fetched
    from engine.service import build_doc
    module = web()
    url = "https://example.com/page"
    doc = build_doc(Fetched(url, 200, "text/html", "<h1>Foxes</h1><p>The red fox lives almost everywhere in the north.</p>"))
    module.engine.docs[module.engine._key(url, None)] = doc
    with TestClient(module.app) as client:
        assert client.post("/size", json={"url": url}).json() == {"tokens": sum(s.tokens for s in doc.slices)}
        assert client.post("/size", json={"url": "https://example.com/unread"}).json() == {"tokens": None}
