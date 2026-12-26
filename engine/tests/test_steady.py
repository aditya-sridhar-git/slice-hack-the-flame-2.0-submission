"""The same question gets the same first page, however slowly a search, a model or one page answers."""
import asyncio
import json
import sys
import time

import httpx

from engine.contracts import FindRequest
from engine.facts import own_manual
from engine.llm import Gemini
from engine.roles import Roles
from engine.search import Hit
from .helpers import LONG, engine, page
from .test_roles_first import SiteTavily, reader

ask = lambda q: FindRequest(contract="agent-search/1", query=q)


def slow_pages(e, delays):
    get, asked = e.fetcher.get, []

    async def slowly(url, *a, **k):
        asked.append(url)
        await asyncio.sleep(delays.get(url, 0))
        return await get(url, *a, **k)
    e.fetcher.get = slowly
    return asked


async def test_the_article_on_the_thing_itself_loads_while_the_model_thinks():
    gem, other = "https://en.wikipedia.org/wiki/Gem_Tower", "https://gems.example/ann"
    e = engine({gem: page(f"<h1>Gem Tower</h1><p>The Gem Tower was designed by Ann Stone.</p><p>{LONG}</p>", "Gem Tower - Wikipedia"),
                other: page(f"<h1>Ann Stone</h1><p>She was the designer of towers.</p><p>{LONG}</p>", "Ann Stone")}, {"*": [other]})
    asked = slow_pages(e, {gem: 2.4})

    async def thinking(*a, **k):
        await asyncio.sleep(2.5)
        return "", []

    async def article(*a):
        return Hit(gem, "Gem Tower")
    e.roles.resolve, e.encyclopedia.find = thinking, article
    got = (await e.find(ask("Gem Tower original designer mother of chief engineer"), end=time.monotonic() + 9))["results"]
    assert got[0]["url"] == gem and asked.count(gem) == 1


async def test_a_side_volume_is_known_by_its_address_before_it_has_loaded():
    title = "Gem 2026 The 64th Annual Meeting of the Association for Gem ..."
    short, long_ = "https://a.example/2026.gem-short.0.pdf", "https://a.example/2026.gem-long.0.pdf"
    e = engine({}, {"*": [Hit(short, title, "Thanks to all."), Hit(long_, title, "Thanks to the chairs.")]})
    slow_pages(e, {short: 30, long_: 30})
    got = (await e.find(ask("most recent Gem conference proceedings front matter: papers accepted"), end=time.monotonic() + 9))["results"]
    assert [r["url"] for r in got[:2]] == [long_, short]
    got = (await e.find(ask("most recent Gem conference proceedings front matter: short papers accepted"), end=time.monotonic() + 9))["results"]
    assert got[0]["url"] == short


def test_the_notes_on_a_version_are_kept_in_its_own_manual():
    assert own_manual("4.2", "https://docs.gem.example/en/6.0/releases/4.2/") == "https://docs.gem.example/en/4.2/releases/4.2/"
    assert own_manual("4.2", "https://docs.gem.example/en/dev/releases/4.2.html") == "https://docs.gem.example/en/4.2/releases/4.2.html"
    for same in ("https://docs.gem.example/en/4.2/releases/4.2/", "https://gem.example/blog/4.2/", "https://docs.gem.example/en/6.0/releases/4.1/", "https://docs.gem.example/en/6.0/topics/"):
        assert own_manual("4.2", same) == same


async def test_the_copy_in_the_versions_own_manual_goes_first():
    notes = lambda v: page(f"<h1>Gem 4.2 release notes</h1><p>April 3, 2023</p><p>Welcome to Gem 4.2, released April 3, 2023.</p><p>Manual {v}. {LONG}</p>", "Gem 4.2 release notes | Gem documentation")
    site = "https://docs.gem.example/en/"
    pages = {f"{site}{v}/releases/4.2/": notes(v) for v in ("6.0", "4.2")}
    for found in ([f"{site}6.0/releases/4.2/", f"{site}4.2/releases/4.2/"], [f"{site}6.0/releases/4.2/"]):
        got = (await engine(pages, {"*": found}).find(ask("Gem 4.2 release date official release notes")))["results"]
        assert got[0]["url"] == f"{site}4.2/releases/4.2/"


async def test_a_question_about_one_winner_gets_that_winners_page():
    prize = "https://www.nobelprize.org/prizes/physics/1972/"
    web = {prize + "summary/": page(f"<h1>The Nobel Prize in Physics 1972</h1><p>Prize for glass theory, shared by Gem and Stone.</p><p>{LONG}</p>", "The Nobel Prize in Physics 1972"),
           prize + "gem/facts/": page(f"<h1>Ann Gem</h1><p>Ann Gem Nobel Prize in Physics 1972. Born: 23 May 1908, Oslo.</p><p>{LONG}</p>", "Ann Gem - Facts")}
    first = lambda q: engine(web, {"*": list(web)}, reader(prize + "summary/", prize + "gem/facts/")).find(ask(q))
    assert (await first("Nobel glass co-laureate later physics prize year"))["results"][0]["url"] == prize + "gem/facts/"
    assert (await first("Nobel physics 1972 laureates glass prize"))["results"][0]["url"] == prize + "summary/"


async def test_two_models_are_asked_at_once_when_the_answer_decides_everything():
    asked = []

    async def web(request):
        model = request.url.path.split("/")[-1].split(":")[0]
        asked.append(model)
        await asyncio.sleep(5 if model == "hangs" else 0.05)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps({"needs": "Ann Stone; birth year", "searches": ["Ann Stone birth"], "site": ""})}]}}]})

    g = Gemini(["k1", "k2"], ["hangs", "works"], httpx.AsyncClient(transport=httpx.MockTransport(web)), hedge_seconds=4)
    g.speed = {"hangs": 0.1, "works": 1}
    started = time.monotonic()
    assert (await Roles(g).resolve("birth year of the most recent gem prize laureate", ["- A result"]))[0] == "Ann Stone; birth year"
    assert time.monotonic() - started < 1 and sorted(asked) == ["hangs", "works"]


def test_a_missing_optional_module_is_not_searched_for_on_every_request():
    from httpcore._synchronization import current_async_library
    searched = []

    class Spy:
        def find_spec(self, name, path=None, target=None):
            searched.append(name)

    async def request():
        return current_async_library()
    sys.meta_path.insert(0, Spy())
    try:
        assert asyncio.run(request()) == "asyncio" and not searched
    finally:
        del sys.meta_path[0]


async def test_the_makers_manual_is_searched_where_the_results_show_it():
    manual = "https://developers.acme.com/run/"
    pages = {manual + "platform/": page(f"<h1>Acme Run platform</h1><p>What Acme Run is.</p><p>{LONG}</p>", "Acme Run platform"),
             manual + "reference/isolation-model/": page(f"<h1>Isolation in Acme Run</h1><p>Each tenant runs in its own isolated sandbox. Patches ship within 24 hours.</p><p>{LONG}</p>", "Isolation in Acme Run")}
    domains = set()

    class Search(SiteTavily):
        async def search(self, query, max_age_days, seconds, domain=None):
            domains.add(domain)
            return [Hit(u, u) for u in (list(pages) if domain == "developers.acme.com" else list(pages)[:1])]
    e = engine(pages, {}, reader(manual + "platform/", manual + "reference/isolation-model/"))  # The model says docs.acme.com.
    e.tavily = Search()
    got = (await e.find(FindRequest(contract="agent-search/1", query="Acme Run launch review", role="security")))["results"]
    assert "developers.acme.com" in domains and "docs.acme.com" not in domains
    assert got[0]["url"] == manual + "reference/isolation-model/"
