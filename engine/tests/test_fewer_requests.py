"""Gemini requests are scarce: one question should cost as few as it can, and questions that come together share one."""
import asyncio
import json
import time

import httpx

from engine.contracts import Account, FindRequest, InspectRequest
from engine.llm import Gemini, LLMUnavailable
from engine.roles import INDIRECT
from engine.search import Hit
from .helpers import LONG, FakeLLM, engine, page

C, NUMBER = "agent-search/1", {"type": "OBJECT", "properties": {"n": {"type": "INTEGER"}}}


def gemini(answer=None, delay=0.0, models=("m1", "m2"), **kw):
    """A Gemini that answers "say 7" with {"n": 7}, also when several such tasks arrive in one request."""
    sent = []

    async def web(request):
        prompt = json.loads(request.content)["contents"][0]["parts"][0]["text"]
        sent.append(prompt)
        await asyncio.sleep(delay)
        say = lambda p: {"n": int(p.split("say ")[1].split()[0])} if "say " in p else {}
        parts = prompt.split("##### task")[1:]
        out = answer(prompt) if answer and answer(prompt) is not None else json.dumps({f"task{p.split()[0]}": say(p) for p in parts} if parts else say(prompt))
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": out}]}}]})
    g = Gemini(["k1", "k2"], list(models), httpx.AsyncClient(transport=httpx.MockTransport(web)), **kw)
    g.prompts = sent
    return g


async def test_questions_that_come_together_share_one_request_and_keep_their_own_answers():
    g = gemini()
    assert await asyncio.gather(*(g.json(f"say {n}", NUMBER, 3, "ranking") for n in (4, 5, 6))) == [{"n": 4}, {"n": 5}, {"n": 6}]
    assert len(g.prompts) == 1 and g.sent["generateContent"] == 1


async def test_a_question_asked_alone_goes_out_at_once_and_unchanged():
    g = gemini(); started = time.monotonic()
    assert await g.json("say 7", NUMBER, 3, "ranking") == {"n": 7} and time.monotonic() - started < 0.4
    assert g.prompts == ["say 7"]


async def test_questions_join_while_another_is_being_answered():
    g = gemini(delay=0.3)

    async def later(n, wait):
        await asyncio.sleep(wait)
        return await g.json(f"say {n}", NUMBER, 3, "ranking")
    assert await asyncio.gather(later(1, 0), later(2, 0.12), later(3, 0.2)) == [{"n": 1}, {"n": 2}, {"n": 3}]
    assert len(g.prompts) == 2


async def test_different_kinds_and_private_pages_do_not_travel_together():
    g = gemini()
    await asyncio.gather(g.json("say 1", NUMBER, 3, "ranking"), g.json("say 2", NUMBER, 3, "meaning"), g.json("say 3", NUMBER, 3), g.json("say 4", NUMBER, 3))
    assert sorted(g.prompts) == ["say 1", "say 2", "say 3", "say 4"]


async def test_long_questions_are_not_squeezed_into_one_request():
    g = gemini(); text = "x" * 40_000
    await asyncio.gather(*(g.json(f"say {n} {text}", NUMBER, 3, "ranking") for n in (1, 2)))
    assert len(g.prompts) == 2


async def test_when_a_shared_answer_is_cut_off_each_question_is_asked_by_itself():
    g = gemini(lambda p: '{"task1": {"n"' if "##### task1" in p else None)
    assert await asyncio.gather(*(g.json(f"say {n}", NUMBER, 3, "ranking") for n in (8, 9))) == [{"n": 8}, {"n": 9}]
    assert len(g.prompts) == 3


async def test_one_missing_answer_does_not_spoil_the_others():
    g = gemini(lambda p: '{"task1": {"n": 1}}' if "##### task1" in p else None)
    got = await asyncio.gather(*(g.json(f"say {n}", NUMBER, 3, "ranking") for n in (1, 2)), return_exceptions=True)
    assert got[0] == {"n": 1} and isinstance(got[1], LLMUnavailable)


async def test_a_caller_that_gives_up_leaves_the_others_alone():
    g = gemini(delay=0.4)
    got = await asyncio.gather(g.json("say 1", NUMBER, 0.2, "ranking"), g.json("say 2", NUMBER, 3, "ranking"), return_exceptions=True)
    assert isinstance(got[0], LLMUnavailable) and got[1] == {"n": 2}


async def test_a_model_gets_its_usual_time_before_a_backup_starts():
    g = gemini(delay=0.3, hedge_seconds=0.05); g.speed = {"m1": 0.3, "m2": 0.3}
    await g.json("say 1", NUMBER, 5)
    assert len(g.prompts) == 1


async def test_the_warm_up_stops_once_two_models_work():
    g = gemini(models=[f"m{i}" for i in range(9)]); await g.warm_up()
    assert len(g.proven) == 3 and g.sent["generateContent"] == 3


def chooser(passages):
    """Ranks the first page first and points at the passages that contain a word."""
    def reply(prompt):
        if "<<<PASSAGES" in prompt:
            return {"best": [int(p.split("]")[0]) for p in prompt.split("\n\n[")[1:] if "128 MB" in p]}
        out = []
        for card in prompt.split("<<<RESULTS")[1].split("\n\n[")[0:] if "<<<RESULTS" in prompt else []:
            label = card.split("]")[0].split("[")[-1].strip()
            shown = card.split("Passages:\n")[1].split("\n(") if "Passages:" in card else []
            out.append({"id": label, "why": "Fits.", "passages": [n for n, p in enumerate(shown, 1) if passages and "128 MB" in p]})
        return {"order": out}
    return FakeLLM(reply)


FILLER = "".join(f"<h2>Topic {i}</h2><p>General words about the plan {i}. {LONG}</p>" for i in range(8))
LIMITS = page(FILLER + f"<h2>Limits</h2><p>Memory limit of the plan is 128 MB. {LONG}</p>")


async def test_one_request_ranks_the_pages_and_chooses_their_passages():
    urls = ["https://a.example/", "https://b.example/"]; llm = chooser(True)
    e = engine({urls[0]: LIMITS, urls[1]: LIMITS.replace("General", "Other")}, {"*": urls}, llm)
    found = (await e.find(FindRequest(contract=C, query="plan memory limit")))["results"]
    for r in found:  # Also on a page further down the list.
        got = await e.inspect(InspectRequest(contract=C, url=r["url"], query="plan memory limit"))
        assert got["outline"][0]["title"].startswith("Limits")
    assert len(found) == 2 and llm.calls == 1


async def test_a_page_is_asked_about_again_when_no_shown_passage_has_the_answer():
    llm = chooser(False); e = engine({"https://a.example/": LIMITS}, {"*": ["https://a.example/"]}, llm)
    await e.find(FindRequest(contract=C, query="plan memory limit"))
    got = await e.inspect(InspectRequest(contract=C, url="https://a.example/", query="plan memory limit"))
    assert got["outline"][0]["title"].startswith("Limits") and llm.calls == 2


async def test_a_document_named_by_its_number_needs_no_ranking():
    rfc, blog = "https://www.rfc-editor.org/rfc/rfc2119.html", "https://blog.example/rfc"
    llm = FakeLLM(lambda p: {"order": [{"id": "R0", "why": "x", "passages": []}]})
    e = engine({rfc: page(f"<h1>RFC 2119</h1><p>SHOULD means there may be valid reasons to ignore it. {LONG}</p>", "RFC 2119"), blog: page(f"<p>RFC 2119 SHOULD explained. {LONG}</p>")}, {"*": [blog]}, llm)
    got = (await e.find(FindRequest(contract=C, query="RFC 2119 meaning of SHOULD")))["results"]
    assert [r["url"] for r in got] == [rfc, blog] and llm.calls == 0 and "SHOULD" in got[0]["why"]


async def test_a_named_document_that_cannot_be_read_does_not_settle_the_question():
    rfc, blog = "https://www.rfc-editor.org/rfc/rfc2119.html", "https://blog.example/rfc"
    llm = FakeLLM(lambda p: {"order": [{"id": "R0", "why": "x", "passages": []}]})
    e = engine({rfc: (403, "no"), blog: page(f"<p>RFC 2119 SHOULD explained. {LONG}</p>")}, {"*": [Hit(rfc, "RFC 2119", "SHOULD means recommended."), blog]}, llm)
    await e.find(FindRequest(contract=C, query="RFC 2119 meaning of SHOULD"))
    assert llm.calls == 1


async def test_a_reference_table_with_the_row_asked_for_needs_no_ranking():
    rows = "".join(f"<tr><td>{i}</td><td>{n}</td><td>{i}</td><td>{i + 1}</td><td>{i + 2}</td><td>{3 * i + 3}</td></tr>" for i, n in enumerate(["Freedonia", "Sylvania", "Ruritania", "Grand Fenwick", "Elbonia", "Genovia", "Latveria", "Wakanda"], 1))
    table = page(f"<h1>1994 Island Games medal table</h1><h2>Medal table</h2><table><tr><th>Rank</th><th>Nation</th><th>Gold</th><th>Silver</th><th>Bronze</th><th>Total</th></tr>{rows}</table><p>{LONG}</p><h2>History</h2><p>{LONG}</p>", "1994 Island Games medal table - Wikipedia")
    url = "https://en.wikipedia.org/wiki/1994_Island_Games_medal_table"; llm = FakeLLM(lambda p: {"order": []})
    got = (await engine({url: table}, {"*": [url]}, llm).find(FindRequest(contract=C, query="1994 Island Games medal table Ruritania silver medals")))["results"]
    assert [r["url"] for r in got] == [url] and llm.calls == 0 and "Ruritania" in got[0]["why"]


async def test_a_signed_in_page_and_a_supplied_site_are_asked_about_alone():
    llm = chooser(True); url = "https://s-abc.example/"
    e = engine({url + "a": LIMITS, url: page(f"<ul><li><a href='/a'>Plan limits</a></li></ul>")}, {}, llm)
    await e.find(FindRequest(contract=C, query="plan memory limit", source={"search_url": url}))
    await e.inspect(InspectRequest(contract=C, url=url + "a", query="other words"))
    e2 = engine({"https://a.example/": LIMITS}, {}, llm)
    await e2.inspect(InspectRequest(contract=C, url="https://a.example/", query="plan memory limit", account=Account(cookie="s=1")))
    assert llm.calls == 3 and set(llm.shared) == {""}


def test_a_name_with_a_hyphen_is_not_an_indirect_question():
    assert not INDIRECT.search("heuristic freshness from Last-Modified") and not INDIRECT.search("first-hand account rules")
    assert INDIRECT.search("last release of Gem") and INDIRECT.search("first winner of the prize")
