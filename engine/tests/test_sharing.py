import asyncio
import time

import pytest

from engine.contracts import Account, EngineError
from engine.fetch import Fetched
from .helpers import engine, page

U = "https://a.example/filing"


class Slow:
    def __init__(self, seconds, fail=False):
        self.seconds, self.fail, self.calls = seconds, fail, 0

    async def get(self, url, seconds, account=None, is_wall=None):
        self.calls += 1
        await asyncio.sleep(self.seconds)
        if self.fail:
            raise EngineError("internal", "Broken.")
        return Fetched(url, 200, "text/html", page(f"<p>Total assets were {self.calls} million.</p>"))


def slow(seconds, **kw):
    e = engine({})
    e.fetcher = Slow(seconds, **kw)
    return e


async def test_a_page_one_call_gave_up_on_is_ready_for_the_next():
    e = slow(0.4)
    with pytest.raises(EngineError):
        await e.load(U, seconds=0.1, outside_help=False)
    started = time.monotonic()
    assert "1 million" in (await e.load(U, seconds=2)).text
    assert e.fetcher.calls == 1 and time.monotonic() - started < 0.39


async def test_a_cancelled_call_does_not_stop_the_download():
    e = slow(0.2)
    t = asyncio.create_task(e.load(U)); await asyncio.sleep(0.05); t.cancel()
    assert (await e.load(U)).text and e.fetcher.calls == 1


async def test_calls_at_the_same_time_share_one_download():
    e = slow(0.1)
    await asyncio.gather(*(e.load(U) for _ in range(5)))
    assert e.fetcher.calls == 1


async def test_a_signed_in_page_is_never_shared_with_other_calls():
    e = slow(0.1)
    who = lambda n: Account(login_url="https://a.example/login", username=n, password="p")
    await asyncio.gather(e.load(U), e.load(U, who("ann")), e.load(U, who("bob")))
    assert e.fetcher.calls == 3


async def test_a_failure_is_tried_again():
    e = slow(0.01, fail=True)
    for _ in range(2):
        with pytest.raises(EngineError):
            await e.load(U, outside_help=False)
    assert e.fetcher.calls == 2


class Stalls(Slow):
    """The first download never finishes; later ones are quick."""
    async def get(self, url, seconds, account=None, is_wall=None):
        self.seconds = 30 if self.calls == 0 else 0.05
        return await super().get(url, seconds, account, is_wall)


async def test_a_stalled_download_is_overtaken_by_a_second_one(monkeypatch):
    monkeypatch.setattr("engine.service.STALL_SECONDS", 0.1)
    e = slow(0); e.fetcher = Stalls(0)
    assert "2 million" in (await e.load(U, seconds=2)).text and e.fetcher.calls == 2


async def test_a_sign_in_is_never_sent_twice(monkeypatch):
    monkeypatch.setattr("engine.service.STALL_SECONDS", 0.05)
    e = slow(0.3)
    await e.load(U, Account(login_url="https://a.example/login", username="ann", password="p"))
    assert e.fetcher.calls == 1


async def test_inspect_answers_in_time_after_a_slow_page_and_a_slow_gemini(monkeypatch):
    from engine.contracts import InspectRequest
    from .helpers import LONG, FakeLLM
    monkeypatch.setattr("engine.service.INSPECT_SECONDS", 0.6)
    asked = []

    class LLM(FakeLLM):
        async def json(self, prompt, schema, seconds, together=False):
            asked.append(seconds)
            return {"best": []}
    e = engine({U: page("".join(f"<h2>Part {i}</h2><p>{LONG}</p>" for i in range(6)))}, llm=LLM())
    assert (await e.inspect(InspectRequest(contract="agent-search/1", url=U, query="part")))["outline"]
    assert asked and max(asked) <= 0.6
