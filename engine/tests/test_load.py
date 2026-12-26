"""Behaviour when many questions arrive in a short time."""
import asyncio
import sys
import time

import engine  # noqa: F401
from engine.service import Engine


class SlowSite:
    """Stands in for the page reader: every page takes a moment."""
    async def get(self, url, seconds, account=None, wall=None):
        from engine.fetch import Fetched
        await asyncio.sleep(1.0 if "slow" in url else 0)
        return Fetched(url, 200, "text/html", "<title>T</title><p>Some words on a page about something.</p>")


async def test_a_page_somebody_waits_for_is_never_cancelled():
    e = Engine(SlowSite(), None, None)
    waiting = asyncio.create_task(e.load("https://x.test/slow", None, 5))
    await asyncio.sleep(0.05)
    async def done():
        return None
    for n in range(300):  # Many pages read and never collected.
        e.reading[f"old{n}"] = (time.monotonic(), asyncio.create_task(done()))
    await asyncio.sleep(0.05)
    for n in range(5):
        await e.load(f"https://x.test/{n}", None, 5)
    assert (await waiting).slices
    assert len(e.reading) <= 201


def test_missing_module_is_not_searched_for_again():
    if sys.modules.get("sniffio", 1) is None:
        start = time.perf_counter()
        for _ in range(1000):
            try:
                import sniffio  # noqa: F401
            except ImportError:
                pass
        assert time.perf_counter() - start < 0.5
