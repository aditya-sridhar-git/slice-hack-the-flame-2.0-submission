"""One question from three jobs: each needs other facts about the same product, stated on other pages of its maker's website."""
import asyncio

import httpx

from engine.contracts import FindRequest, InspectRequest, OpenRequest
from engine.needs import by_facts, is_home, is_maker, names_it, other_edition, siblings, source_worth, standard_needs
from engine.roles import Roles
from engine.search import Hit, is_preview, owner_of, page_behind
from .helpers import FakeLLM, FakeTavily, engine, page

C, HOME = "agent-search/1", "https://acme.com"
FILLER = "Read on to learn how teams build with it every day. " * 14
PAGES = {
    f"{HOME}/run/pricing": page(f"<h1>Acme Run pricing</h1><p>{FILLER}</p><h2>Billing by instance</h2><p>The first 240,000 seconds each month are free. After that a second costs $0.000018.</p>"
                                f"<h2>About our regions</h2><p>{FILLER}</p><h2>Billing by request</h2><p>The first 2 million requests each month are free. After that a million requests cost $0.40.</p>", "Pricing | Acme Run"),
    f"{HOME}/docs/run/limits": page(f"<h1>Acme Run limits</h1><p>{FILLER}</p><h2>Memory</h2><p>One instance may have at most 32 GB of memory and 8 CPUs.</p><h2>Time</h2><p>A request may run for at most 60 minutes.</p>", "Limits | Acme Run"),
    f"{HOME}/docs/run/security": page(f"<h1>Acme Run security</h1><p>{FILLER}</p><h2>Isolation</h2><p>Every customer's code runs in a virtual machine of its own, isolated from other customers.</p>"
                                      "<h2>Encryption</h2><p>Data is encrypted at rest, with your own key if you like.</p>", "Security | Acme Run"),
    f"{HOME}/docs/sheets/limits": page(f"<h1>Acme Sheets limits</h1><p>A sheet may have 512 MB and 90 columns. {FILLER}</p>", "Limits | Acme Sheets"),
    f"{HOME}/blog/run-is-here": page(f"<h1>Acme Run is here</h1><p>At launch in 2019 a second costs $0.0001. {FILLER}</p>", "Acme Run is here"),
}
PLACES = {"product": "Acme Run", "runs_code": True, "sites": ["acme.com"], "prices": [f"{HOME}/run/pricing"], "limits": [f"{HOME}/docs/run/limits", f"{HOME}/docs/run/never-existed"], "security": [f"{HOME}/docs/run/security"], "terms": [], "support": []}


class SiteTavily(FakeTavily):
    async def search(self, query, max_age_days, seconds, domain=None):
        self.asked = [*getattr(self, "asked", []), (query, domain)]
        return [Hit(u, u) for u in (f"{HOME}/blog/run-is-here", f"{HOME}/docs/sheets/limits")]


def model(match, places=PLACES):
    """Gemini as this engine uses it for roles: one question for the addresses, one for the passages."""
    asked = []

    def reply(prompt):
        kind = "places" if "Where does the maker" in prompt else "match" if "They need these facts" in prompt else "other"
        asked.append(kind)
        return places if kind == "places" else match(prompt) if kind == "match" else {"best": []} if kind == "other" and "numbers of the passages" in prompt else {"order": []}
    llm = FakeLLM(reply)
    llm.asked = asked
    return llm


def label(prompt, *words):
    """The label of the first passage that holds all the words, such as R2.1."""
    return next((l.split(":", 1)[0] for l in prompt.replace("\n\n[R", "\n[R").split("\nR") if all(w in l for w in words)), "")


def shop(llm):
    e = engine(PAGES, None, llm)
    e.tavily = SiteTavily()
    return e


async def ask(e, role, query="Acme Run launch review"):
    return (await e.find(FindRequest(contract=C, query=query, role=role)))["results"]


async def first_passage(e, url, query="Acme Run launch review"):
    outline = (await e.inspect(InspectRequest(contract=C, url=url, query=query)))["outline"]
    return (await e.open(OpenRequest(contract=C, url=url, slice_id=outline[0]["slice_id"])))["content"]


def by_words(prompt):
    first = prompt.split("fact1: ")[1].split("\n")[0]
    words = ("$0.000018",) if "price" in first else ("32 GB",) if "largest" in first else ("virtual machine of its own",)
    got = label(prompt, *words)
    return {f"fact{n}": ["R" + got] if n == 1 and got else [] for n in range(1, 5)}


async def test_three_jobs_get_three_first_pages_and_the_maker_is_looked_up_once():
    e = shop(llm := model(by_words))
    finance, engineer, security = await asyncio.gather(ask(e, "finance"), ask(e, "engineering"), ask(e, "security"))
    assert [r[0]["url"] for r in (finance, engineer, security)] == [f"{HOME}/run/pricing", f"{HOME}/docs/run/limits", f"{HOME}/docs/run/security"]
    assert llm.asked.count("places") == 1 and llm.asked.count("match") == 3
    assert finance[0]["why"].startswith("States the price")


async def test_facts_are_looked_for_on_the_makers_site_and_breaches_everywhere():
    e = shop(model(by_words))
    await ask(e, "security")
    where = dict(e.tavily.asked)
    assert next(d for q, d in where.items() if "isolation" in q and d) == ["acme.com"] and next(d for q, d in where.items() if "breach" in q) is None
    assert all("launch review" not in q for q in where)  # Those words would only find reviews.


async def test_an_address_that_does_not_exist_is_never_listed():
    assert not any("never-existed" in r["url"] for r in await ask(shop(model(by_words)), "engineering"))


async def test_both_ways_of_billing_come_back_although_one_was_chosen():
    e = shop(model(by_words))
    text = await first_passage(e, (await ask(e, "finance"))[0]["url"])
    assert "240,000 seconds" in text and "2 million requests" in text


async def test_without_gemini_the_words_and_amounts_decide():
    def nothing(prompt):
        raise httpx.ConnectError("off")
    e = shop(None)
    results = await ask(e, "finance")
    assert results and "sheets" not in results[0]["url"]


async def test_a_claim_without_an_amount_does_not_count_as_a_price():
    def claims(prompt):
        return {f"fact{n}": ["R" + label(prompt, "Acme Sheets limits")] if n == 1 else [] for n in range(1, 4)}
    assert "sheets" not in (await ask(shop(model(claims)), "finance"))[0]["url"]


async def test_a_sister_product_comes_after_the_one_asked_about():
    pages = PAGES | {f"{HOME}/docs/run/{name}": page(f"<h1>Acme Run {name}</h1><p>{FILLER}</p><h2>Size</h2><p>{says}</p>", f"{name} | Acme Run") for name, says in (("start", "An instance gets up to 32 GB of memory."), ("deploy", "An image may have 10 GB."))}

    def sister_first(prompt):
        return {f"fact{n}": ["R" + label(prompt, "Acme Sheets limits"), "R" + label(prompt, "gets up to 32 GB")] if n == 1 else [] for n in range(1, 4)}
    e = engine(pages, None, model(sister_first, PLACES | {"limits": [f"{HOME}/docs/run/start", f"{HOME}/docs/run/deploy"]}))
    e.tavily = SiteTavily()
    urls = [r["url"] for r in await ask(e, "engineering")]
    assert urls[0] == f"{HOME}/docs/run/start" and f"{HOME}/docs/sheets/limits" in urls


async def test_a_product_name_has_to_be_in_the_question():
    r = Roles(FakeLLM(lambda p: PLACES | {"product": "Something Else"}))
    await r.whereabouts("Acme Run launch review")
    assert "Else" not in r.name("Acme Run launch review")
    r = Roles(FakeLLM(lambda p: PLACES | {"sites": ["https://Docs.Acme.com/run", "not a site"], "prices": ["ftp://acme.com/x", "https://acme.com/run/pricing"]}))
    got = await r.whereabouts("Acme Run launch review")
    assert got["sites"] == ["docs.acme.com"] and got["prices"] == ["https://acme.com/run/pricing"] and r.name("Acme Run launch review") == "Acme Run"


async def test_a_failed_lookup_is_asked_again_next_time():
    answers = [None, PLACES]

    def reply(prompt):
        got = answers.pop(0)
        return got
    r = Roles(FakeLLM(reply))
    assert await r.whereabouts("Acme Run") == {} and (await r.whereabouts("Acme Run"))["sites"] == ["acme.com"]


def test_what_each_job_checks_first():
    assert "price" in standard_needs("CFO finance")[0].fact and standard_needs("nurse") == ()
    assert "largest sizes" in standard_needs("engineering")[0].fact and "rate limits" in standard_needs("engineering", runs_code=False)[0].fact


def test_a_fact_needs_its_figure_or_event():
    price, breach = standard_needs("finance")[0], standard_needs("security")[3]
    assert price.shown_by("It costs \u20b9750 per user") and price.shown_by("0.40 USD per million") and not price.shown_by("See our price list for prices")
    assert breach.shown_by("On 12 May 2025 an attacker read tickets in a breach") and not breach.shown_by("Prevents unauthorized access to your data")


def test_a_promise_counts_for_more_than_a_post_a_story_or_a_forum():
    worth = lambda path, title="": source_worth("engineering", "Acme Run", f"https://acme.com{path}", title, True)
    assert worth("/docs/run/limits") > worth("/docs/run/start") > worth("/run") > worth("/customers/big-bank") > worth("/blog/run-limits") > worth("/community/t/limits")
    assert worth("/docs/run/release-notes") == worth("/blog/x")
    outside = lambda url, title, told=False: source_worth("security", "Acme Run", url, title, False, told)
    assert outside("https://news.example/acme-breach", "Acme breach", True) > outside("https://news.example/acme-breach", "Acme breach") > outside("https://news.example/other", "Another breach", True)


def test_a_limits_page_of_a_sister_product_is_not_the_place():
    assert is_home("engineering", "Acme Run", "https://acme.com/docs/run/limits", "Limits") and not is_home("engineering", "Acme Run", "https://acme.com/docs/sheets/limits", "Limits | Acme Sheets")
    assert names_it("Acme", "https://acme.com/limits", "Limits")  # The maker's only product.
    found = [f"{HOME}/docs/run/a", f"{HOME}/docs/run/b", f"{HOME}/docs/sheets/limits"]
    assert siblings("Acme Run", found) == {found[2]} and siblings("Acme Run", found[1:]) == set()


def test_the_page_for_everyone_and_not_for_one_edition():
    there = {"docs.acme.com/en/run/limits"}
    assert other_edition("https://docs.acme.com/en/server@3.2/run/limits", there) and other_edition("https://docs.acme.com/en/v2/run/limits", there)
    assert not other_edition("https://docs.acme.com/en/run/limits", there) and not other_edition("https://docs.acme.com/en/v2/run/quotas", there)


def test_who_owns_an_address():
    assert owner_of("docs.fly.io") == "fly.io" and owner_of("www.acme.co.uk") == "acme.co.uk" and owner_of("a.b.gov.uk") == "b.gov.uk"
    assert is_maker("docs.acme.dev", ["acme.com"]) and is_maker("run.acme.com", ["docs.acme.com"]) and not is_maker("acme.evil.com", ["acme.com"]) and not is_maker("reviews-of-acme.dev", ["acme.com"])


def test_an_address_ending_in_dev_is_not_a_preview_copy():
    assert not is_preview("go.dev") and not is_preview("docs.acme.dev") and is_preview("dev.acme.com") and is_preview("docs-staging.acme.com")


async def test_a_page_on_a_dev_address_is_not_pushed_down():
    pages = {"https://acme.dev/release": page(f"<h1>Acme 2.4 is released</h1><p>Acme 2.4 came out on 11 February 2025. {FILLER}</p>", "Acme 2.4 is released"),
             "https://other.example/list": page(f"<h1>Some releases</h1><p>We list software. {FILLER}</p>", "Some releases")}
    e = engine(pages, {"*": ["https://acme.dev/release", "https://other.example/list"]})
    assert (await e.find(FindRequest(contract=C, query="Acme 2.4 release")))["results"][0]["url"] == "https://acme.dev/release"


def test_the_plain_text_copy_leads_to_the_page():
    assert page_behind("https://docs.acme.com/run/limits.md") == "https://docs.acme.com/run/limits"
    assert page_behind("https://docs.acme.com/run/limits/index.md?fresh=20260904") == "https://docs.acme.com/run/limits/"
    assert page_behind("https://github.com/acme/run/blob/main/README.md") is None and page_behind("https://acme.com/pricing") is None


async def test_a_page_and_its_plain_text_copy_are_listed_once():
    body = page(f"<h1>Acme limits</h1><p>A file may have 5 GB. {FILLER}</p>", "Acme limits")
    copy = httpx.Response(200, text=f"# Acme limits\n\nA file may have 5 GB. {FILLER}", headers={"content-type": "text/markdown"})
    e = engine({"https://docs.acme.com/limits": body, "https://docs.acme.com/limits.md": copy}, {"*": ["https://docs.acme.com/limits.md"]})
    assert [r["url"] for r in (await e.find(FindRequest(contract=C, query="Acme file limits")))["results"]] == ["https://docs.acme.com/limits"]


async def test_a_page_that_moved_is_cited_where_it_is_now():
    moved = lambda to: httpx.Response(301, headers={"location": to})
    pages = {"https://old.example/guide": moved("https://new.example/guide"), "https://new.example/guide": page(f"<h1>Acme guide</h1><p>{FILLER}</p>", "Acme guide"),
             "https://shop.example/acme": moved("https://consent.example/ask"), "https://consent.example/ask": page(f"<h1>Acme shop</h1><p>Before you go on. {FILLER}</p>", "Acme shop")}
    e = engine(pages, {"*": ["https://old.example/guide", "https://shop.example/acme"]})
    assert {r["url"] for r in (await e.find(FindRequest(contract=C, query="Acme guide")))["results"]} == {"https://new.example/guide", "https://shop.example/acme"}


def test_first_the_fact_needed_most_then_what_is_still_missing():
    rows = {0: {1: 1.0, 2: 1.0}, 1: {0: 1.0}, 2: {0: 0.9, 1: 0.9}, 3: {3: 1.0}}
    listed = by_facts(rows, lambda page, fact: 1.0)
    assert [i for i, _ in listed][:2] == [2, 0] and listed[0][1] == [0, 1] and listed[1][1][0] == 2
    assert [i for i, _ in by_facts(rows, lambda page, fact: 0.1 if page == 2 else 1.0)][0] == 1  # A poor source loses its lead.
