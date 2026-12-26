import asyncio

import httpx
import pytest

import engine.fetch as fetch
from engine.contracts import EngineError
from engine.fetch import Fetcher
from .helpers import Web, engine, page, public


def fetcher(pages, resolver=public):
    return Fetcher(httpx.AsyncClient(transport=httpx.MockTransport(Web(pages))), resolver)


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.8", "169.254.169.254", "::1", "192.168.1.1"])
async def test_private_addresses_are_blocked(ip):
    async def r(_): return [ip]
    with pytest.raises(EngineError) as e:
        await fetcher({}, r).get("http://inside.example/")
    assert e.value.code == "blocked"


async def test_redirect_to_a_private_address_is_blocked():
    async def r(host): return ["10.0.0.1"] if host == "inside.example" else ["93.184.216.34"]
    f = fetcher({"https://a.example/": httpx.Response(302, headers={"location": "http://inside.example/"})}, r)
    with pytest.raises(EngineError) as e:
        await f.get("https://a.example/")
    assert e.value.code == "blocked"


async def test_file_urls_and_binary_pages_are_unsupported():
    f = fetcher({"https://a.example/x.zip": httpx.Response(200, content=b"PK", headers={"content-type": "application/zip"})})
    for url in ("file:///etc/passwd", "https://a.example/x.zip"):
        with pytest.raises(EngineError) as e:
            await f.get(url)
        assert e.value.code == "unsupported"


async def test_oversized_page_is_cut_and_flagged(monkeypatch):
    monkeypatch.setattr(fetch, "MAX_BYTES", 5000)
    doc = await engine({"https://a.example/": page("<p>Many words here.</p>" * 2000)}).load("https://a.example/")
    assert "partial" in [w["code"] for w in doc.warnings] and doc.slices


async def test_missing_page_says_not_found():
    doc = await engine({}).load("https://a.example/gone")
    assert [w["code"] for w in doc.warnings] == ["not_found"] and doc.slices == []


async def test_slow_page_times_out():
    async def slow(_): await asyncio.sleep(20)
    f = Fetcher(httpx.AsyncClient(transport=httpx.MockTransport(slow)), public)
    with pytest.raises(EngineError):
        await f.get("https://a.example/", 0.3)
