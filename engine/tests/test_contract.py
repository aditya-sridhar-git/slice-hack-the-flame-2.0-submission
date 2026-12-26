import httpx
import pytest

from engine.api import create_app
from engine.contracts import LIMITS
from .helpers import engine, page

U = "https://a.example/"
C = {"contract": "agent-search/1"}


async def post(path, body, e=None):
    app = create_app(e or engine({U: page("<h1>Ferry</h1><p>Sails at 9.</p>" + "<p>More.</p>")}, {"*": [U]}))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t") as c:
        r = await c.post(path, json=body)
        return r.json(), len(r.content)


async def test_all_three_calls_have_the_agreed_shape():
    f, _ = await post("/find", C | {"query": "ferry", "role": None, "freshness": None})
    assert set(f["results"][0]) == {"url", "title", "date", "trust", "why"} and 0 <= f["results"][0]["trust"] <= 1 and f["results"][0]["date"] is None
    i, _ = await post("/inspect", C | {"url": U, "query": "ferry"})
    assert set(i) == {"outline", "warnings"} and set(i["outline"][0]) == {"slice_id", "kind", "title", "tokens"}
    o, _ = await post("/open", C | {"url": U, "slice_id": i["outline"][0]["slice_id"]})
    assert set(o) == {"slice_id", "kind", "content", "date", "warnings"}


@pytest.mark.parametrize("bad", [{"query": "x", "freshness": {"max_age_days": 0}}, {"query": "x", "freshness": {"max_age_days": "soon"}}, {"query": 5}, {}])
async def test_bad_requests_get_a_contract_error(bad):
    got, _ = await post("/find", C | bad)
    assert got["error"]["code"] == "unsupported"


async def test_wrong_contract_and_unexpected_failure():
    assert (await post("/find", {"contract": "other/9", "query": "x"}))[0]["error"]["code"] == "unsupported"
    e = engine({}); e.find = lambda r: 1 / 0
    assert (await post("/find", C | {"query": "x"}, e))[0]["error"]["code"] == "internal"


async def test_limits_hold_for_many_large_results():
    pages = {f"https://s{i}.example/": page(f"<p>ferry {'wörd ' * 3000}{i}</p>", "ferry " * 200) for i in range(15)}
    got, size = await post("/find", C | {"query": "ferry"}, engine(pages, {"*": list(pages)}))
    assert len(got["results"]) == 10 and size <= LIMITS["/find"] and all(len(r["why"]) <= 300 for r in got["results"])
    big = page("".join(f"<h2>{'Long title ' * 40}{i}</h2><p>{'text. ' * 90}</p>" for i in range(400)))
    got, size = await post("/inspect", C | {"url": U, "query": "title"}, engine({U: big}))
    assert len(got["outline"]) <= 200 and size <= LIMITS["/inspect"] and all(len(w["detail"]) <= 300 for w in got["warnings"])
