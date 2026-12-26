"""The first result for finance, engineering or security states what that role needs, on the maker's own page."""
from engine.contracts import FindRequest, InspectRequest, OpenRequest
from engine.needs import by_facts, standard_needs

from .helpers import *  # noqa: F401,F403


def test_a_line_that_points_elsewhere_states_nothing():
    apart, keys, *_ = standard_needs("security")
    assert keys.shown_by("Each tenant runs in its own sandbox. Files are encrypted at rest.")
    assert not keys.shown_by("For encryption at rest and customer managed keys, see Data protection. To learn more about isolation, refer to the guide.")
    assert not keys.shown_by("- Learn more about encryption at rest") and not keys.shown_by("Refer to Encryption for customer managed keys.")
    # The fact itself with a reference behind it is still the fact.
    assert keys.shown_by("All data is encrypted at rest, see the whitepaper.") and keys.shown_by("Data is encrypted at rest. For details, see Keys.")
    limits = standard_needs("engineering")
    assert limits[1].shown_by("Up to 15 minutes (see Limits).") and limits[0].shown_by("For more than 128 MB, choose a larger size.")


def test_a_fact_is_settled_by_the_page_that_states_it_as_surely_as_any():
    # Nothing is sure here. Still the second page should add something, and not say the same again.
    rows = {0: {0: 0.25}, 1: {0: 0.25}, 2: {1: 0.25}}
    assert [i for i, _ in by_facts(rows, lambda page, fact: 1.0)] == [0, 2, 1]
    # A page that hardly states a fact leaves it open when another states it well.
    assert [i for i, _ in by_facts({0: {0: 0.9, 1: 0.1}, 1: {0: 0.8}, 2: {1: 0.9}}, lambda page, fact: 1.0)] == [0, 2, 1]


FILL = "<p>" + "Ordinary words about the service and its use. " * 30 + "</p>"
DOCS = "https://docs.acme.com/run"
INDEX, KEYS, MODEL = f"{DOCS}/security.html", f"{DOCS}/security-encryption.html", f"{DOCS}/security-overview"
QUOTAS, MEMORY, OTHER = f"{DOCS}/quotas", f"{DOCS}/configuring/memory", "https://tips.other.net/acme-run-security"
SITE = {
    INDEX: page(f"<h1>Security in Acme Run</h1><p>For encryption at rest and customer managed keys, see Data encryption.</p>{FILL}", "Security in Acme Run"),
    KEYS: page(f"<h1>Data encryption for Acme Run</h1><p>Settings are always encrypted at rest. You can choose a customer managed key instead.</p>{FILL}", "Data encryption for Acme Run"),
    MODEL: page(f"<h1>Security overview of Acme Run</h1><p>Each instance is isolated by a hypervisor.</p><h2>Keys</h2><p>Images are encrypted at rest. You can use a customer managed key.</p><h2>Updates</h2><p>Patches ship within a day.</p>{FILL}", "Security overview of Acme Run"),
    OTHER: page(f"<h1>Acme Run security tips</h1><p>Isolate your functions, patch your packages and encrypt data at rest.</p>{FILL}", "Acme Run security tips"),
    QUOTAS: page(f"<h1>Acme Run quotas</h1><table><tr><th>What</th><th>Limit</th></tr><tr><td>Services</td><td>1000</td></tr><tr><td>Timeout</td><td>60 minutes</td></tr></table>{FILL}", "Acme Run quotas"),
    MEMORY: page(f"<h1>Memory for Acme Run</h1><table><tr><th>CPUs</th><th>Memory</th></tr><tr><td>1 vCPU</td><td>Up to 4 GiB</td></tr><tr><td>2 vCPU</td><td>Up to 8 GiB</td></tr><tr><td>8 vCPU</td><td>4 to 32 GiB</td></tr></table>{FILL}", "Memory for Acme Run"),
}


class SiteTavily(FakeTavily):
    async def search(self, query, max_age_days, seconds, domain=None):
        return await super().search(query, max_age_days, seconds)


def reader(*first):
    """Gemini plans a search and likes the given pages best, in this order."""
    def reply(prompt):
        if "searches:" in prompt:
            return {"needs": "Is it safe?", "searches": ["acme run overview", "acme run details"], "site": "docs.acme.com"}
        if "Rank search results" in prompt:
            blocks = dict((b.split("\nURL: ")[1].split("\n")[0], b.split("]")[0]) for b in prompt.split("\n\n[")[1:] + [prompt.split("<<<RESULTS\n[")[1]] if "\nURL: " in b)
            return {"order": [{"id": blocks[u], "why": "Fits."} for u in first if u in blocks]}
        return {"best": [0]}
    return FakeLLM(reply)


async def firsts(role, urls, liked):
    e = engine(SITE, {"*": urls}, reader(*liked))
    e.tavily = SiteTavily({"*": urls})
    got = await e.find(FindRequest(contract="agent-search/1", query="Acme Run launch review", role=role, freshness=None))
    return e, [r["url"] for r in got["results"]]


async def test_security_starts_with_the_makers_page_that_states_the_protections():
    _, got = await firsts("security", [OTHER, INDEX, KEYS], [OTHER, INDEX, KEYS])
    assert got[0] == KEYS and set(got) == {KEYS, OTHER, INDEX}  # The index page only says where to read about it.
    _, got = await firsts("security", [OTHER, KEYS, INDEX, MODEL], [OTHER, KEYS, MODEL])
    assert got[0] == MODEL


async def test_an_engineer_sees_which_memory_goes_with_which_cpu_and_then_the_quotas():
    _, got = await firsts("engineering", [OTHER, QUOTAS, MEMORY], [QUOTAS, OTHER, MEMORY])
    assert got[:2] == [MEMORY, QUOTAS]


async def test_one_page_on_sizes_is_enough():
    twin = f"{DOCS}/configuring/jobs/memory"
    SITE[twin] = SITE[MEMORY].replace("Memory for Acme Run", "Memory for Acme Run jobs")
    _, got = await firsts("engineering", [OTHER, QUOTAS, MEMORY, twin], [MEMORY, twin, OTHER, QUOTAS])
    assert got[:2] == [MEMORY, QUOTAS]


async def test_a_short_page_is_given_whole_to_a_role():
    words = "The service keeps this in order for every reader. " * 20
    url = f"{DOCS}/keys"
    e = engine({url: page(f"<h1>Keys in Acme Run</h1><p>You can choose a customer managed key to encrypt your settings. {words}</p><h2>Watching your keys</h2><p>Calls that use a customer managed key are logged. {words}</p>", "Keys in Acme Run")}, {}, FakeLLM())
    ask = lambda: e.inspect(InspectRequest(contract="agent-search/1", url=url, query="Acme Run launch review"))
    assert 2 <= len((await e.load(url, None, 5)).slices) <= 3 and "+" not in (await ask())["outline"][0]["slice_id"]
    e.hints[f"{url}|Acme Run launch review"] = (0, "Acme Run launch review (the reader's role is security; they need to know: who holds the keys)")
    top = (await ask())["outline"][0]
    text = (await e.open(OpenRequest(contract="agent-search/1", url=url, slice_id=top["slice_id"])))["content"]
    assert "encrypt your settings" in text and "are logged" in text
