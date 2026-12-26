import pytest

from engine.contracts import EngineError, InspectRequest, OpenRequest
from .helpers import LONG, engine, page

U = "https://a.example/"


def ask(q="limit"): return InspectRequest(contract="agent-search/1", url=U, query=q)
def op(i): return OpenRequest(contract="agent-search/1", url=U, slice_id=i)


async def test_every_listed_slice_opens_as_listed():
    e = engine({U: page("".join(f"<h2>Part {i}</h2><p>Limit {i} applies. {LONG}</p>" for i in range(8)))})
    for s in (await e.inspect(ask()))["outline"]:
        got = await e.open(op(s["slice_id"]))
        assert got["slice_id"] == s["slice_id"] and got["kind"] == s["kind"] and s["title"].removeprefix("Best passages: ").split(";")[0].split(":")[0] in got["content"]


async def test_unknown_slice_is_not_found():
    with pytest.raises(EngineError) as err:
        await engine({U: page("<p>x y z</p>")}).open(op("nope"))
    assert err.value.code == "not_found"


async def test_opens_after_the_cache_is_gone_but_never_returns_changed_text():
    pages = {U: page("<p>The limit is 100.</p>")}
    e = engine(pages)
    sid = (await e.inspect(ask()))["outline"][0]["slice_id"]
    e.docs.clear()
    assert "100" in (await e.open(op(sid)))["content"]
    e.docs.clear(); pages[U] = page("<p>The limit is 50.</p>")
    with pytest.raises(EngineError):
        await e.open(op(sid))


async def test_long_page_lists_the_best_sections_first_and_says_so():
    e = engine({U: page("".join(f"<h2>Part {i}</h2><p>Text {i}. {LONG}</p>" for i in range(60)) + "<h2>Uploads</h2><p>Uploads limit: 100 a minute.</p>")})
    got = await e.inspect(ask("uploads limit per minute"))
    assert got["outline"][0]["title"] == "Uploads" and len(got["outline"]) < 60 and got["warnings"][0]["code"] == "other"


async def test_an_answer_in_two_places_can_be_opened_as_one_exact_bundle():
    from .helpers import FakeLLM
    body = "".join(f"<h2>Part {i}</h2><p>Fact {i}. {LONG}</p>" for i in range(6))
    e = engine({U: page(body)}, llm=FakeLLM(lambda p: {"best": [int(x.split("]")[0]) for x in p.split("\n\n[")[1:] if "Fact 2" in x or "Fact 5" in x]}))
    first = (await e.inspect(ask("facts")))["outline"][0]
    got = await e.open(op(first["slice_id"]))
    assert "Fact 2." in got["content"] and "Fact 5." in got["content"] and "Fact 1." not in got["content"] and got["slice_id"] == first["slice_id"]
    with pytest.raises(EngineError):
        await e.open(op(first["slice_id"] + "+nope"))


async def test_a_bundle_reads_in_page_order():
    from .helpers import FakeLLM
    body = "".join(f"<h2>Part {i}</h2><p>Fact {i}. {LONG}</p>" for i in range(6))
    pick = lambda p: {"best": [int(x.split("]")[0]) for w in ("Fact 4", "Fact 1") for x in p.split("\n\n[")[1:] if w in x]}
    e = engine({U: page(body)}, llm=FakeLLM(pick))
    got = await e.open(op((await e.inspect(ask("facts")))["outline"][0]["slice_id"]))
    assert got["content"].index("Fact 1.") < got["content"].index("Fact 4.")


async def test_an_introduction_brings_the_table_below_it():
    from .helpers import FakeLLM
    table = "<table><tr><th>Requests<th>Price</tr><tr><td>Extra million<td>$0.30</tr></table>"
    body = f"<h2>About</h2><p>{LONG}</p><h2>Plans</h2><p>Minimum $5. {LONG}</p><h2>Usage</h2><p>Usage is billed monthly.</p>{table}" + "".join(f"<h2>Part {i}</h2><p>{LONG}</p>" for i in range(4))
    for wanted in (("Usage is billed",), ("Minimum $5", "Usage is billed")):
        pick = lambda p: {"best": [int(x.split("]")[0]) for w in wanted for x in p.split("\n\n[")[1:] if w in x]}
        e = engine({U: page(body)}, llm=FakeLLM(pick))
        got = await e.open(op((await e.inspect(ask("cost")))["outline"][0]["slice_id"]))
        assert all(w in got["content"] for w in (*wanted, "$0.30"))
        assert got["content"].index("Usage is billed") < got["content"].index("$0.30")


async def test_a_table_from_another_section_or_a_huge_one_is_not_added():
    from .helpers import FakeLLM
    rows = "".join(f"<tr><td>Item number {i} of a long price list<td>{i}</tr>" for i in range(80))
    for middle in ("<h2>Other</h2><table><tr><th>A<th>B</tr><tr><td>stray<td>1</tr></table>", f"<table><tr><th>A<th>stray</tr>{rows}</table>"):
        body = f"<h2>About</h2><p>{LONG}</p><h2>Usage</h2><p>Usage is billed monthly. {LONG}</p>{middle}" + "".join(f"<h2>Part {i}</h2><p>{LONG}</p>" for i in range(4))
        e = engine({U: page(body)}, llm=FakeLLM(lambda p: {"best": [int(x.split("]")[0]) for x in p.split("\n\n[")[1:] if "Usage is billed" in x]}))
        got = await e.open(op((await e.inspect(ask("cost")))["outline"][0]["slice_id"]))
        assert "Usage is billed" in got["content"] and "stray" not in got["content"]


async def test_vectors_are_only_asked_for_when_a_page_has_more_passages_than_gemini_reads():
    from .helpers import FakeLLM
    for parts, used in ((10, False), (30, True)):
        asked = []
        e = engine({U: page("".join(f"<h2>Part {i}</h2><p>Text {i}. {LONG}</p>" for i in range(parts)))}, llm=FakeLLM(lambda p: {"best": [0]}, lambda t: asked.append(t) or [1.0, 0.0]))
        await e.inspect(ask("text"))
        assert bool(asked) == used


async def test_without_gemini_the_best_passages_come_together_and_not_a_bare_heading():
    body = f"<h2>Upload limits</h2><p>See below.</p><h2>Quotas</h2><p>Uploads are capped at 100 a minute. {LONG}</p>" + "".join(f"<h2>Part {i}</h2><p>Other {i}. {LONG}</p>" for i in range(6))
    e = engine({U: page(body)})
    first = (await e.inspect(ask("upload limits")))["outline"][0]
    assert "100 a minute" in (await e.open(op(first["slice_id"])))["content"]
