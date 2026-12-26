import asyncio
import json

import httpx

from engine.contracts import FindRequest
from engine.facts import Fact, same_edition
from engine.llm import Gemini
from engine.roles import INDIRECT
from engine.search import Hit, original_address
from engine.standards import Standards
from .helpers import LONG, engine, page

C = "agent-search/1"


async def test_the_backup_request_goes_to_another_model():
    asked = []

    async def web(request):
        model = request.url.path.split("/")[-1].split(":")[0]
        asked.append(model)
        if model == "hangs":
            await asyncio.sleep(5)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps({"a": 1})}]}}]})

    g = Gemini(["k1", "k2", "k3"], ["hangs", "works"], httpx.AsyncClient(transport=httpx.MockTransport(web)), hedge_seconds=0.05)
    g.speed = {"hangs": 0.1, "works": 1}
    assert await g.json("x", {}, 2) == {"a": 1} and asked == ["hangs", "works"]
    asked.clear()
    assert await g.json("x", {}, 2) == {"a": 1} and asked == ["works"]  # It is not tried first again.


def test_a_password_in_a_link_is_dropped():
    assert original_address("https://ann:pw@en.wikipedia.org/wiki/Oak") == "https://en.wikipedia.org/wiki/Oak" and original_address("https://ann:pw@a.example/x?y=1") == "https://a.example/x?y=1"


async def test_a_standard_named_by_number_is_looked_up():
    s = Standards()
    assert [h.url for h in await s.find("RFC 2119 meaning of SHOULD", 1)] == ["https://www.rfc-editor.org/rfc/rfc2119.html"]
    assert [h.url for h in await s.find("PEP 8 line length", 1)] == ["https://peps.python.org/pep-0008/"]
    assert not await s.find("RFC 2119 or RFC 8174", 1) and not await s.find("what is an RFC", 1)


def test_other_versions_of_the_same_manual_page_are_left_out():
    pages = [("https://db.example/docs/18/types.html", "DB: 18: 8.1. Types"), ("https://www.db.example/docs/9.1/types.html", "DB: 9.1: Types"), ("https://db.example/docs/18/index.html", "DB: 18: Index"), ("https://b.example/9/types.html", "Other")]
    assert same_edition("DB 18 numeric types", pages) == {1} and same_edition("DB numeric types", pages) == set()


def test_prize_winners_without_a_name_are_worked_out():
    assert all(INDIRECT.search(q) for q in ("Prize for glass chemistry Oslo born co-laureate birth", "peace prize Paris born co-recipient", "medicine laureate born in Rome"))


def test_a_heading_with_years_does_not_state_an_event():
    f = Fact("Statue dedication year")
    assert not f.states("After dedication, early years 1933 to 1982") and f.states("It was dedicated on October 28, 1886.")


async def test_the_main_volume_goes_first():
    vol = lambda n: page(f"<h1>Proceedings of the Conference</h1><p>Volume {n}</p><h2>Message from the Program Chairs</h2><p>Papers accepted: {n}00. {LONG}</p>", f"Proceedings of the Conference Volume {n}")
    e = engine({"https://a.example/v2": vol(2), "https://a.example/v1": vol(1)}, {"*": [Hit("https://a.example/v2", "Proceedings Volume 2"), Hit("https://a.example/v1", "Proceedings Volume 1")]})
    assert (await e.find(FindRequest(contract=C, query="Glass conference proceedings front matter papers accepted")))["results"][0]["url"] == "https://a.example/v1"


async def test_the_release_before_a_version_is_not_that_version():
    assert INDIRECT.search("Gem LTS release before 24.04 release date")
    e = engine({"https://a.example/24.04": page(f"<h1>Gem 24.04</h1><p>25 April 2024</p><p>{LONG}</p>", "Gem 24.04")}, {"*": [Hit("https://a.example/24.04", "Gem 24.04")]})
    await e.find(FindRequest(contract=C, query="Gem LTS release before 24.04 release date"))
    assert not e.version
