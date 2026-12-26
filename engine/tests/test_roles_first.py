"""The first result for finance, engineering or security states what that role needs, on the maker's own page."""
import asyncio

import pytest

from engine.contracts import EngineError, FindRequest, InspectRequest, OpenRequest
from engine.roles import better_lead, free_amounts, leads, protections, said_by, sizes_table, standing_searches, with_figures
from engine.slice import Slice

from .helpers import *  # noqa: F401,F403


def make(i, kind, title, body, n=100):
    return Slice(f"s{i}", kind, title, f"{title}\n\n{body}", n, False)


RATES = "| Resource | Price |\n| --- | --- |\n| CPU | $0.000018 |\n| Memory | $0.000002 |"
PRICES = [
    make(0, "section", "Acme Run pricing", "You pay only for what you use."),
    make(1, "section", "Pricing > Always-on billing", "Free tier:\n- CPU - First 240,000 seconds free per month"),
    make(2, "table", "Pricing > Always-on billing > North", RATES),
    make(3, "section", "Pricing > Billing by request", "Free tier:\n- CPU - First 180,000 seconds free per month\n- Requests - 3 million requests free per month"),
    make(4, "table", "Pricing > Billing by request > North", RATES),
    make(5, "section", "Pricing > Example 1", "The free tier provides 3 million requests per month, 400,000 seconds free per month and 5 GB free per month."),
]


def test_free_amounts_are_counted_line_by_line():
    assert free_amounts("- CPU - First 180,000 seconds free per month\n- Requests - 3 million requests free per month") == 2
    assert free_amounts("The free tier includes one million requests and 400,000 GB-seconds per month.") == 1
    assert free_amounts("| First 1 million requests/month | Free |") == 1
    assert free_amounts("Feel free to contact us 24 hours a day.") == 0 and free_amounts("Start for free today.") == 0


def test_the_free_allowance_comes_with_the_prices():
    chosen = with_figures("finance", PRICES, [0, 2, 4], [0, 2, 4, 1, 3, 5])
    assert {2, 4, 3, 1} <= set(chosen[:5]) and chosen.index(3) < chosen.index(1) and 5 not in chosen[:4]
    assert with_figures("engineering", PRICES, [0], [0, 1, 2, 3, 4, 5]) == [0]


def test_protections_are_statements_and_not_pointers():
    assert protections("Each tenant runs in its own sandbox. You can use a customer managed key. Files are encrypted at rest. Patches ship within a day.") == {"apart", "keys", "stored", "fixes"}
    assert protections("For encryption at rest and customer managed keys, see Data protection. To learn more about isolation, refer to the guide.") == set()


def test_security_gets_a_passage_for_each_protection():
    page = [make(0, "section", "Security", "This page covers security."),
            make(1, "section", "Security > Sandbox", "Each instance is isolated by a virtual machine."),
            make(2, "section", "Security > Sandbox details", "The sandbox filters system calls."),
            make(3, "section", "Security > Keys", "You can use a customer managed key to encrypt disks."),
            make(4, "section", "Security > Updates", "The base image is patched every week.")]
    chosen = with_figures("security", page, [1, 2, 0], [1, 2, 0, 3, 4])
    assert chosen[0] == 1 and {3, 4} <= set(chosen[:4])
    assert with_figures("security", page[:1], [0], [0]) == [0]


def test_which_memory_goes_with_which_cpu():
    assert sizes_table("| CPUs | Memory |\n| --- | --- |\n| 1 vCPU | Up to 4 GiB |\n| 2 vCPU | Up to 8 GiB |\n| 8 vCPU | 4 to 32 GiB |")
    assert not sizes_table("| What | Limit |\n| --- | --- |\n| CPU | 8 |\n| Memory | 32 GiB |\n| Services | 1000 |")


def test_the_maker_speaks_first_hand_in_its_manual_not_in_its_forum():
    order = sorted(["https://blog.other.net/a", "https://acme.com/blog/run", "https://learn.acme.com/answers/questions/5", "https://docs.acme.com/run/security"], key=lambda u: said_by(u, "acme.com"))
    assert order[0] == "https://docs.acme.com/run/security" and order[1] == "https://acme.com/blog/run"
    assert said_by("https://learn.acme.com/answers/questions/5", "acme.com") == said_by("https://blog.other.net/a", "acme.com")


def test_the_usual_searches_of_a_role_need_no_model():
    found = standing_searches("security", "Acme Run launch review")
    assert len(found) == 2 and all(q.startswith("Acme Run") and "review" not in q for q in found) and any("keys" in q for q in found)
    assert standing_searches("planner of a festival", "Acme Run") == [] and standing_searches(None, "Acme Run") == []


# ---- through find ----------------------------------------------------------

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
    assert got[0] == KEYS and got.index(INDEX) < got.index(OTHER)
    _, got = await firsts("security", [OTHER, KEYS, INDEX, MODEL], [OTHER, KEYS, MODEL])
    assert got[0] == MODEL


async def test_an_engineer_sees_which_memory_goes_with_which_cpu_and_then_the_quotas():
    _, got = await firsts("engineering", [OTHER, QUOTAS, MEMORY], [QUOTAS, OTHER, MEMORY])
    assert got[:2] == [MEMORY, QUOTAS]


async def test_the_usual_searches_do_not_wait_for_the_model():
    e, _ = await firsts("security", [OTHER, KEYS], [OTHER, KEYS])
    assert set(e.tavily.queries[:3]) == {"Acme Run launch review", *standing_searches("security", "Acme Run launch review")}


def test_the_passage_that_says_what_enforces_the_isolation_is_kept():
    page = [make(0, "section", "Security > Keys", "You can use a customer managed key. Disks are encrypted at rest."),
            make(1, "section", "Security > Sandboxes for tools", "Start a sandbox from your code. A sandbox can run a script."),
            make(2, "section", "Security > Egress", "Traffic is isolated with a firewall."),
            make(3, "section", "Security > Compute", "Each instance is isolated from every other by a boundary that a hypervisor enforces."),
            make(4, "section", "Security > Updates", "The base image is patched every week.")]
    chosen = with_figures("security", page, [0, 1, 2], [0, 1, 2, 4, 3])
    assert chosen[0] == 0 and {3, 4} <= set(chosen[:3])


def test_a_page_on_the_product_goes_before_one_on_a_part_of_it():
    text = [make(0, "section", "Keys", "Files are encrypted at rest. You can use a customer managed key.")]
    whole = leads("security", "Acme Run launch review", "https://docs.acme.com/run/data-encryption", "Data encryption for Acme Run - Acme Run", text)
    part = leads("security", "Acme Run launch review", "https://docs.acme.com/run/widget-encryption", "Encryption for Widgets - Acme Run", text)
    assert whole > part > 0
    fuller = [*text, make(1, "section", "Updates", "Patches ship weekly.")]
    assert leads("security", "Acme Run launch review", "https://docs.acme.com/run/security", "Security overview | Docs", fuller) > whole


def test_forms_of_one_word_count_once():
    page = [make(0, "section", "Security > Keys", "You can use a customer managed key. Disks are encrypted at rest."),
            make(1, "section", "Security > Network", "A sandbox may talk to other sandboxes. Sandboxed code of other customers is multi-tenant and sandboxing isolates it."),
            make(2, "section", "Security > Compute", "Each instance is sandboxed from\nevery other by a boundary that a virtual machine monitor enforces.")]
    assert with_figures("security", page, [0, 1], [0, 1, 2])[:2] == [0, 2]


async def test_one_page_on_sizes_is_enough():
    twin = f"{DOCS}/configuring/jobs/memory"
    SITE[twin] = SITE[MEMORY].replace("Memory for Acme Run", "Memory for Acme Run jobs")
    _, got = await firsts("engineering", [OTHER, QUOTAS, MEMORY, twin], [MEMORY, twin, OTHER, QUOTAS])
    assert got[:2] == [MEMORY, QUOTAS]


def test_free_rows_of_other_products_do_not_replace_the_price():
    plan = lambda name, price: f"| Plan | {name} |\n| --- | --- |\n| Free | 1,000 per day |\n| Free extra | 10 per month |\n| Paid | {price} |"
    page = [make(0, "section", "Pricing", "The paid plan has a minimum charge of $7 per month."),
            make(1, "section", "Pricing > Notes", "Prices are in dollars."),
            make(2, "table", "Pricing > Run", "| Plan | Requests |\n| --- | --- |\n| Free | 5,000 per day |\n| Paid | $0.40 per extra million, $0.02 per second |"),
            make(3, "table", "Pricing > Queues", plan("Messages", "$0.90 per million, $1 per GB")), make(4, "table", "Pricing > Files", plan("Files", "$0.80 per GB, $2 per million"))]
    chosen = with_figures("finance", page, [0, 1, 2], [0, 1, 2, 3, 4])
    assert {0, 2} <= set(chosen[:3])


def test_a_fuller_page_leads_only_when_it_says_clearly_more():
    assert better_lead({"a": 4, "b": 9}, ["a", "b"]) == "b" and better_lead({"a": 0, "b": 5}, ["a", "b"]) == "b"
    assert better_lead({"a": 4, "b": 5}, ["a", "b"]) == "b"  # As much, and about the product as a whole.
    assert better_lead({"a": 4, "b": 6}, ["a", "b"]) is None and better_lead({"a": 5, "b": 5}, ["a", "b"]) is None and better_lead({}, []) is None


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


async def test_the_page_on_memory_for_services_goes_before_its_twins():
    sizes = SITE[MEMORY]
    pages = {f"{DOCS}/configuring/{part}/{what}": sizes.replace("Memory for Acme Run", f"Configure {what} for {part} | Acme Run") for part in ("jobs", "services") for what in ("cpu", "memory-limits")}
    SITE.update(pages)
    _, got = await firsts("engineering", [QUOTAS, *pages], [f"{DOCS}/configuring/jobs/memory-limits", f"{DOCS}/configuring/services/cpu", QUOTAS])
    assert got[:2] == [f"{DOCS}/configuring/services/memory-limits", QUOTAS]


def test_the_table_of_sizes_is_in_the_answer():
    page = [make(0, "section", "Memory > Set the limit", "Open the console and choose a value."),
            make(1, "section", "Memory > Roles", "You need the editor role."),
            make(2, "table", "Memory > Needed for each CPU value", "| CPUs | Memory |\n| --- | --- |\n| 1 vCPU | Up to 4 GiB |\n| 2 vCPU | Up to 8 GiB |\n| 8 vCPU | 4 to 32 GiB |")]
    assert with_figures("engineering", page, [0, 1], [0, 1, 2])[0] == 2
    assert with_figures("engineering", page, [0, 2, 1], [0, 1, 2]) == [0, 2, 1]


def test_a_raw_copy_of_a_registry_leads_to_the_registry():
    from engine.search import original_address
    whole = "https://www.iana.org/assignments/media-types"
    for copy in ("/media-types.txt", "/media-types.xml", "/media-types.xhtml", "/image.csv"):
        assert original_address(whole + copy) == whole
    assert original_address("https://www.iana.org/go/rfc2781") == "https://www.iana.org/go/rfc2781"
    assert original_address("https://example.org/assignments/a/a.txt") == "https://example.org/assignments/a/a.txt"


async def test_pages_from_the_first_searches_load_while_other_searches_are_slow():
    import time

    class Slow(SiteTavily):
        async def search(self, query, max_age_days, seconds, domain=None):
            if query in ("acme run overview", "acme run details"):
                await asyncio.sleep(5)
            return await super().search(query, max_age_days, seconds, domain)
    urls = [OTHER, QUOTAS, MEMORY]
    e = engine(SITE, {"*": urls}, reader(QUOTAS, MEMORY))
    e.tavily, get, asked = Slow({"*": urls}), e.fetcher.get, []

    async def slowly(url, *a, **k):
        asked.append(url)
        if url == MEMORY:
            await asyncio.sleep(2.4)
        return await get(url, *a, **k)
    e.fetcher.get = slowly
    got = await e.find(FindRequest(contract="agent-search/1", query="Acme Run launch review", role="engineering", freshness=None), end=time.monotonic() + 9)
    assert got["results"][0]["url"] == MEMORY and asked.count(MEMORY) == 1


async def test_a_page_that_failed_ahead_of_time_is_tried_again():
    e = engine({KEYS: SITE[KEYS]}, {}, FakeLLM())
    get, tries = e.fetcher.get, []

    async def flaky(url, *a, **k):
        tries.append(url)
        if len(tries) == 1:
            raise EngineError("internal", "Try later.")
        return await get(url, *a, **k)
    e.fetcher.get = flaky
    e.load_ahead([KEYS])
    await asyncio.wait(set(e.ahead))
    assert (await e.load(KEYS, None, 5)).slices and len(tries) == 2 and not e.ahead
