import httpx

from engine.contracts import FindRequest, InspectRequest, OpenRequest
from engine.llm import Gemini
from engine.rank import states_date_of, versions
from engine.search import Hit
from .helpers import FakeLLM, engine


def test_a_version_with_the_day_it_came_out():
    assert states_date_of("4.7", "Widget 4.7 is released\n\nThe Widget Team\n13 August 2024\n\nToday we...")
    assert states_date_of("4.7.0", "| 2024-08-13 | 4.7.0 |") and states_date_of("4.7", "widget4.7.0 (released 2024-08-13)")
    assert states_date_of("4.7", "Widget 4.7 release notes - August 13, 2024")


def test_another_version_or_no_day_does_not_count():
    assert not states_date_of("4.7", "| 4.7.3 | 2024-10-01 |") and not states_date_of("4.7", "14.7 came out on 2024-10-01")
    assert not states_date_of("4.7", "| Widget 4.7 | supported | 4.7.11 | 2026-02-03 |")
    assert not states_date_of("4.7", "Widget 4.7 arrives six months after 4.6.")
    assert versions("Widget 4.7 release date, not 4.7.") == ["4.7"] and versions("as of March 1 2025") == []


async def test_the_page_and_passage_that_give_the_day_come_first():
    a, b = "https://widget.example/doc/4.7", "https://widget.example/history"
    filler = "".join(f"<h2>Part {i}</h2><p>{'The widget 4.7 tool gained better options for builders. ' * 12}</p>" for i in range(6))
    e = engine({a: f"<h1>Widget 4.7 notes</h1><p>Widget 4.7 arrives six months after 4.6.</p>{filler}",
                b: "<h1>Release history</h1>" + "".join(f"<h2>widget 4.{n}.0 (released 2024-0{n}-13)</h2><p>{'Widget release with fixes to the tool and compiler. ' * 12}</p>" for n in range(9, 3, -1))},
               {"*": [Hit(a, "Widget 4.7 notes"), Hit(b, "Release history")]},
               FakeLLM(lambda p: {"order": [{"id": "R0", "why": "Notes of 4.7."}, {"id": "R1", "why": "History."}], "passages": []} if "Rank search results" in p else {"best": []}))
    q = "Widget 4.7 release date"
    assert (await e.find(FindRequest(contract="agent-search/1", query=q)))["results"][0]["url"] == b
    top = (await e.inspect(InspectRequest(contract="agent-search/1", url=b, query=q)))["outline"][0]
    assert "2024-07-13" in (await e.open(OpenRequest(contract="agent-search/1", url=b, slice_id=top["slice_id"])))["content"]


async def test_a_used_up_key_does_not_hide_a_good_model_at_the_start():
    async def handler(request):
        return httpx.Response(429 if request.headers["x-goog-api-key"] == "k1" else 200, json={"candidates": []})
    g = Gemini(["k1", "k2"], ["m"], httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    await g.warm_up()
    assert "m" in g.proven
