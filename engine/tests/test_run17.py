import json

import httpx

import re

from engine.contracts import FindRequest, InspectRequest
from engine.encyclopedia import people_named, possible_titles
from engine.facts import Fact, pages_for_version, series_asked
from engine.fetch import Fetched
from engine.search import facts_pages, named_site
from engine.service import address_to_cite, article_address
from .helpers import LONG, FakeLLM, engine, page

WIKI = "https://en.wikipedia.org/wiki/"


def ask(query):
    return FindRequest(contract="agent-search/1", query=query)


def titles(found):
    """The encyclopedia's own title check, for a set of article names."""
    def reply(request):
        asked = request.url.params["titles"].split("|")
        return httpx.Response(200, json={"query": {"pages": [{"title": t} if t in found else {"title": t, "missing": True} for t in asked]}})
    return reply


async def test_an_article_is_cited_under_its_real_name():
    body = page(f"<h1>Gem Bridge</h1><p>Gem Bridge opened in 1931.</p><p>{LONG}</p>", "Gem Bridge", f'<link rel="canonical" href="{WIKI}Gem_Bridge">')
    e = engine({WIKI + "Gem_Bridge,_Ohio": body, WIKI + "Gem_Bridge": body}, {"*": [WIKI + "Gem_Bridge,_Ohio"]})
    got = (await e.find(ask("Gem bridge opening year")))["results"]
    assert [r["url"] for r in got] == [WIKI + "Gem_Bridge"]
    seen = len(e.web.seen)
    assert (await e.inspect(InspectRequest(contract="agent-search/1", url=got[0]["url"], query="Gem bridge opening year")))["outline"]
    assert len(e.web.seen) == seen  # Already read under its other name.


async def test_other_sites_keep_the_address_that_was_found():
    # A manual for version 13 calls the newest version's page canonical; that is another page.
    old = "https://docs.acme.example/13/types.html"
    e = engine({old: page(f"<h1>Types</h1><p>A gem takes 4 bytes.</p><p>{LONG}</p>", "Types", '<link rel="canonical" href="https://docs.acme.example/current/types.html">')}, {"*": [old]})
    assert (await e.find(ask("acme 13 gem type size")))["results"][0]["url"] == old


def test_the_facts_page_beside_a_laureates_other_pages():
    prize = "https://www.nobelprize.org/prizes/physics/1901/"
    assert facts_pages([prize + "gem/biographical/"]) == {prize + "gem/biographical/": prize + "gem/facts/"}
    assert facts_pages([prize + "gem/speedread/"])[prize + "gem/speedread/"] == prize + "gem/facts/"
    assert facts_pages([prize + "ceremony-speech/"])[prize + "ceremony-speech/"] == prize + "summary/"
    assert facts_pages([prize + "gem/facts/", prize + "summary/", "https://example.org/prizes/physics/1901/gem/biographical/"]) == {}


async def test_a_laureates_facts_come_before_the_life_story():
    prize = "https://www.nobelprize.org/prizes/physics/1901/gem/"
    web = {prize + "biographical/": page(f"<h1>Ann Gem</h1><p>Ann Gem was born in Oslo on 3 May 1850.</p><p>{LONG}</p>", "Ann Gem - Biographical"),
           prize + "facts/": page(f"<h1>Ann Gem</h1><p>Nobel Prize in Physics 1901. Born: 3 May 1850, Oslo, Norway. Prize share: 1/1</p><p>{LONG}</p>", "Ann Gem - Facts")}
    got = (await engine(web, {"*": [prize + "biographical/"]}).find(ask("Nobel physics 1901 Ann Gem birth")))["results"]
    assert [r["url"] for r in got][:2] == [prize + "facts/", prize + "biographical/"]


def test_names_a_question_may_mean():
    assert possible_titles("Gem Tower Oslo namesake engineer history")[:3] == ["Gem Tower Oslo namesake engineer history", "Gem Tower Oslo namesake engineer", "Gem Tower Oslo namesake"]
    assert "Gem Tower" in possible_titles("Gem Tower Oslo namesake") and "Gem" not in possible_titles("Gem Tower Oslo namesake")
    assert "Gem Bridge" in possible_titles("who designed the Gem Bridge")
    # Nothing is named, only described; or a person is wanted and not the thing.
    assert possible_titles("longest river within British Columbia namesake") == []
    assert possible_titles("birth year of the engineer the Gem Tower is named for") == []
    assert possible_titles("Gem Tower opening hours") == []


async def test_the_article_on_the_thing_itself_is_offered_for_its_namesake():
    people = [f"https://people{n}.example/gem" for n in range(4)]
    web = {u: page(f"<h1>Ann Gem {n}</h1><p>Ann Gem was an engineer, writer {n} says.</p><p>{LONG}</p>", f"Ann Gem {n}") for n, u in enumerate(people)}
    web[WIKI + "Gem_Tower"] = page(f"<h1>Gem Tower</h1><p>{LONG}</p><h2>History</h2><p>It is named after the engineer Ann Gem.</p><h2>Visitors</h2><p>{LONG}</p><h2>Upkeep</h2><p>{LONG}</p>", "Gem Tower")
    web["https://en.wikipedia.org/w/api.php"] = titles({"Gem Tower"})
    e = engine(web, {"*": people})
    query = "Gem Tower Oslo namesake engineer"
    assert WIKI + "Gem_Tower" in [r["url"] for r in (await e.find(ask(query)))["results"]][:2]
    outline = (await e.inspect(InspectRequest(contract="agent-search/1", url=WIKI + "Gem_Tower", query=query)))["outline"]
    assert outline[0]["title"].endswith("History")


async def test_no_article_and_no_answer_change_nothing():
    for reply in (titles(set()), (500, "down")):
        e = engine({"https://a.example/": page(f"<h1>Gem Tower</h1><p>{LONG}</p>", "A"), "https://en.wikipedia.org/w/api.php": reply}, {"*": ["https://a.example/"]})
        assert [r["url"] for r in (await e.find(ask("Gem Tower namesake")))["results"]] == ["https://a.example/"]


def test_a_text_that_says_whose_name_it_is():
    name, maker = Fact("Gem Tower namesake"), Fact("Gem Bridge original designer")
    assert name.kind == "name" and name.states("It is named after the engineer Ann Gem.") and name.states("renamed in honor of Ann Gem") and not name.states("Ann Gem was an engineer.")
    assert maker.kind == "maker" and maker.states("The bridge was designed by Ann Gem.") and not maker.states("Its design is admired.")
    assert Fact("birth year of the engineer the Gem Tower is named for").kind == "birth"
    assert not Fact("graphic designer salary")


TABLE = "<table><tr><th>Name</th><th>Storage Size</th><th>Range</th></tr>" + "".join(f"<tr><td>{n}</td><td>{s}</td><td>{r}</td></tr>" for n, s, r in (
    ("tiny gem", "1 byte", "0 to 255"), ("large gem", "8 bytes", "15 digits"), ("round gem", "4 bytes", "6 digits"))) + "</table>"


async def test_the_explanation_of_the_rows_asked_for_comes_with_the_table():
    url = "https://acme.example/types.html"
    body = f"<h1>Gem Types</h1><p>{LONG}</p><h2>Table 2. Gem Types</h2>{TABLE}<h2>Integer gems</h2><p>{LONG} The tiny gem holds 255.</p><h2>Floating gems</h2><p>The round gem has a range of 1E-37 to 1E+37. The large gem has a range of 1E-307 to 1E+308.</p><h2>More</h2><p>{LONG}</p>"
    e = engine({url: page(body, "Gem Types")})
    query = "Acme gem types table storage size range round gem large gem"
    first = (await e.inspect(InspectRequest(contract="agent-search/1", url=url, query=query)))["outline"][0]
    from engine.contracts import OpenRequest
    text = (await e.open(OpenRequest(contract="agent-search/1", url=url, slice_id=first["slice_id"])))["content"]
    assert "8 bytes" in text and "1E-307" in text and "holds 255" not in text


async def test_the_named_official_site_is_searched_without_waiting_for_the_model():
    asked = []

    class Site:
        async def search(self, query, max_age_days, seconds, domain=None):
            asked.append((query, domain))
            return []
    e = engine({}, llm=FakeLLM(lambda prompt: asked.append("model") or {"needs": "", "searches": ["Ann Gem"], "site": ""}))
    e.tavily = Site()
    await e.find(ask("Nobel physics Oslo born laureate birth"))
    assert ("Nobel physics Oslo born laureate birth", "nobelprize.org") in asked[:asked.index("model")]


def test_the_page_for_the_version_asked_for():
    docs = "https://www.acme.example/docs/"
    assert pages_for_version("Acme DB 18 gem types", [docs + "13/types.html", docs + "9.6/types.html"]) == [docs + "18/types.html"]
    assert pages_for_version("Acme DB 18 gem types", [docs + "18/types.html", docs + "13/types.html"]) == []
    assert pages_for_version("Acme DB gem types", [docs + "13/types.html"]) == []
    assert pages_for_version("top 18 gems", ["https://news.example/2/gems.html"]) == []


async def test_the_version_asked_for_is_read_even_if_the_search_missed_it():
    docs = "https://www.acme.example/docs/"
    web = {f"{docs}{v}/types.html": page(f"<h1>Gem types</h1><p>In Acme {v} a gem takes 4 bytes.</p><p>{LONG}</p>", f"Acme {v}: Gem types") for v in (13, 18)}
    assert [r["url"] for r in (await engine(web, {"*": [docs + "13/types.html"]}).find(ask("Acme 18 gem types size")))["results"]] == [docs + "18/types.html"]


async def test_the_prize_page_that_other_official_pages_link_to():
    site = "https://www.nobelprize.org/"
    links = "".join(f'<a href="/prizes/{x}/">More about this prize</a>' for x in ("physics/1901/gem/facts", "chemistry/1911/gem/facts"))
    web = {site + "laureate/900": page(f"<h1>Ann Gem</h1><p>Ann Gem has two prizes.</p>{links}<p>{LONG}</p>", "Ann Gem"),
           site + "prizes/chemistry/1911/gem/facts/": page(f"<h1>Ann Gem</h1><p>Nobel Prize in Chemistry 1911. Born: 3 May 1850, Oslo.</p><p>{LONG}</p>", "Ann Gem - Facts")}
    web |= {f"https://other{n}.example/": page(f"<h1>Gems {n}</h1><p>Nobel chemistry gem woman prize year {n}.</p><p>{LONG}</p>", f"Gems {n}") for n in range(4)}
    got = [r["url"] for r in (await engine(web, {"*": [site + "laureate/900", *(u for u in web if "other" in u)]}).find(ask("Nobel chemistry gem woman laureate prize year")))["results"]]
    assert site + "prizes/chemistry/1911/gem/facts/" in got[:3] and not any("physics" in u for u in got)


def test_the_person_a_description_turned_out_to_mean():
    query = "biography birth year of the original Gem Bridge designer"
    assert people_named(query, "Ann B. Gemson, designer of the Gem Bridge; birth year", ["Ann Gemson biography"]) == ["Ann B. Gemson", "Ann Gemson"]
    assert people_named(query, "", []) == []


async def test_the_life_story_of_that_person_is_among_the_first_three():
    sites = [f"https://www.nasa.gov/gem{n}" for n in range(4)]
    web = {u: page(f"<h1>Ann Gemson {n}</h1><p>Ann Gemson, born 3 May 1850, was an engineer.</p><p>Note {n}. {LONG}</p>", f"Ann Gemson {n}") for n, u in enumerate(sites)}
    web[WIKI + "Ann_Gemson"] = page(f"<h1>Ann Gemson</h1><p>Ann Gemson (3 May 1850 – 1 June 1900) designed bridges.</p><p>{LONG}</p>", "Ann Gemson")
    web["https://en.wikipedia.org/w/api.php"] = titles({"Ann Gemson"})

    def reply(prompt):
        if "It describes something without naming it" in prompt:
            return {"needs": "Ann Gemson; birth year", "searches": ["Ann Gemson biography"], "site": ""}
        return {"order": [{"id": f"R{n}", "why": "Fits."} for n in range(4)]}
    got = (await engine(web, {"*": sites}, FakeLLM(reply)).find(ask("birth year of the original Gem Bridge designer")))["results"]
    assert WIKI + "Ann_Gemson" in [r["url"] for r in got][:3]


def test_an_article_about_a_version_is_not_its_release():
    blog = "\n".join(["Faster maps in Gem 1.24, 26 March 2025", "Gem 1.24 is released!, 11 February 2025", "Gem 1.24 Release Candidate 1 is released, 12 December 2024",
                      "Loops in Gem 1.23, 3 September 2024", "Gem 1.23 is released, 13 August 2024", "Trying loops in Gem 1.23, 2 May 2024", "Gem 1.22 is released!, 6 February 2024"])
    assert series_asked("newest Gem first stable feature series as of March 1 2025", [blog]) == "1.24"
    assert series_asked("previous to newest Gem first stable feature series as of March 1 2025", [blog]) == "1.23"
    assert series_asked("newest Gem first stable feature series as of August 1 2024", [blog]) is None  # 1.22 is the only one out.
    # Without the word, the earliest day stands for the version.
    assert series_asked("newest Gem 3.x series as of March 1 2025", ["3.2.1 | 2025-02-20\n3.2.0 | 2025-01-05\n3.1.0 | 2024-09-05\n3.0.0 | 2024-05-05"]) == "3.2"


def test_an_older_date_in_the_text_about_a_version_is_not_its_release():
    news = "\n".join(["2025-11-04 - Version 3.51.0", "Version 3.51.0 is the first major update since the", "anniversary edition on 2025-05-29. Version 3.51.0", "has new gems.",
                      "2025-05-29 - Version 3.50.0", "2025-02-06 - Version 3.49.0", "2024-10-21 - Version 3.47.0"])
    assert series_asked("previous to newest Gem 3.x minor series as of June 1 2025", [news]) == "3.49"
    assert series_asked("newest Gem 3.x minor series as of June 1 2025", [news]) == "3.50"


def test_the_facts_page_is_found_with_or_without_a_final_slash():
    p = "https://www.nobelprize.org/prizes/physics/1901/"
    for u in ("gem/biographical/", "gem/biographical", "gem/questions-and-answers", "gem", "gem/", "gem/biographical/?print=1"):
        assert facts_pages([p + u]) == {p + u: p + "gem/facts/"}, u
    for u in ("ceremony-speech", "press-release/", "presentation", "popular-information"):
        assert facts_pages([p + u]) == {p + u: p + "summary/"}, u
    for u in ("gem/facts/", "gem/facts", "summary/", "summary", ""):
        assert facts_pages([p + u]) == {}, u


async def test_the_prize_page_leads_to_the_winner_born_in_the_town_named():
    site = "https://www.nobelprize.org/prizes/physics/1901/"
    names = {"gem": "Oslo", "stone": "Lima", "rock": "Rome"}
    web = {site + "summary/": page("<h1>Physics 1901</h1><p>Three shared the gem prize.</p>" + "".join(f'<a href="/prizes/physics/1901/{n}/facts/">{n}</a>' for n in names) + f"<p>{LONG}</p>", "Physics 1901")}
    web |= {f"{site}{n}/facts/": page(f"<h1>Ann {n.title()}</h1><p>Ann {n.title()} Nobel Prize in Physics 1901. Born: 3 May 1850, {town}, there.</p><p>{LONG}</p>", f"Ann {n.title()} - Facts") for n, town in names.items()}
    web |= {f"https://other{n}.example/": page(f"<h1>Gems {n}</h1><p>Nobel gem effect physics laureate birth {n}.</p><p>{LONG}</p>", f"Gems {n}") for n in range(4)}
    got = [r["url"] for r in (await engine(web, {"*": [site + "summary", *(u for u in web if "other" in u)]}).find(ask("Nobel gem effect physics Lima born laureate birth")))["results"]]
    assert got[0] == site + "stone/facts/"


def people_first(prompt):
    found = re.findall(r"\[(R\d+)\][^\n]*\nURL: (\S+)", prompt)
    return {"order": [{"id": i, "why": "Fits."} for i, u in sorted(found, key=lambda x: "wikipedia" in x[1])]}


async def test_the_article_on_the_thing_itself_comes_first_when_asked_who_made_it():
    sites = [f"https://www.nasa.gov/gem{n}" for n in range(4)]
    web = {u: page(f"<h1>Ann Gemson {n}</h1><p>The Gem Bridge was designed by Ann Gemson.</p><p>Note {n}. {LONG}</p>", f"Ann Gemson {n}") for n, u in enumerate(sites)}
    web[WIKI + "Gem_Bridge"] = page(f"<h1>Gem Bridge</h1><p>The Gem Bridge was designed by Ann Gemson.</p><p>{LONG}</p>", "Gem Bridge")
    web["https://en.wikipedia.org/w/api.php"] = titles({"Gem Bridge"})
    got = (await engine(web, {"*": sites}, FakeLLM(people_first)).find(ask("Gem Bridge original designer")))["results"]
    assert got[0]["url"] == WIKI + "Gem_Bridge"


async def test_a_prize_with_one_winner_leads_to_that_winner():
    site = "https://www.nobelprize.org/prizes/peace/1901/"
    web = {site + "summary/": page(f'<h1>Peace 1901</h1><p>The Gem Committee won the peace prize.</p><a href="/prizes/peace/1901/gem/facts/">Gem Committee</a><a href="/prizes/peace/1901/ceremony-speech/">Speech</a><p>{LONG}</p>', "Peace 1901"),
           site + "gem/facts/": page(f"<h1>Gem Committee</h1><p>Nobel Peace Prize 1901. Founded: 1850, Oslo.</p><p>{LONG}</p>", "Gem Committee - Facts")}
    web |= {f"https://other{n}.example/": page(f"<h1>Gems {n}</h1><p>Nobel Peace Prize of the Gem Committee {n}.</p><p>{LONG}</p>", f"Gems {n}") for n in range(4)}
    got = [r["url"] for r in (await engine(web, {"*": [site + "summary/", *(u for u in web if "other" in u)]}).find(ask("Gem Committee first Nobel Peace Prize")))["results"]]
    assert site + "gem/facts/" in got[:3]


def test_a_page_cannot_pass_itself_off_as_another_site():
    page_ = Fetched("https://copy.example/docs/gem", 200, "text/html", '<html><head><link rel="canonical" href="https://gem.example/docs/gem"></head><body><p>Gem.</p></body></html>')
    assert article_address(page_) == "https://copy.example/docs/gem"


async def test_a_shared_prize_offers_every_winner():
    site = "https://www.nobelprize.org/prizes/chemistry/1901/"
    web = {site + "summary/": page("<h1>Chemistry 1901</h1><p>Two shared the gem prize.</p>" + "".join(f'<a href="/prizes/chemistry/1901/{n}/facts/">{n}</a>' for n in ("gem", "stone")) + f"<p>{LONG}</p>", "Chemistry 1901")}
    web |= {f"{site}{n}/facts/": page(f"<h1>{first} {n.title()}</h1><p>{first} {n.title()} Nobel Prize in Chemistry 1901. Born: 3 May 1850, Oslo.</p><p>{LONG}</p>", f"{first} {n.title()} - Facts") for n, first in (("gem", "Ann"), ("stone", "Karl"))}
    web |= {f"https://other{n}.example/": page(f"<h1>Gems {n}</h1><p>Nobel chemistry gem man co-laureate birth {n}.</p><p>{LONG}</p>", f"Gems {n}") for n in range(4)}

    def reply(prompt):
        if "It describes something without naming it" in prompt:
            return {"needs": "Karl Stone; birth date", "searches": ["Karl Stone birth date"], "site": ""}
        return {"order": []}
    got = [r["url"] for r in (await engine(web, {"*": [site + "summary/", *(u for u in web if "other" in u)]}, FakeLLM(reply)).find(ask("Nobel chemistry gem male co-laureate birth")))["results"]]
    assert got[0] == site + "stone/facts/"


def test_a_moved_site_is_cited_at_its_new_address():
    assert address_to_cite("https://gemlang.example/blog/gem1", "https://gem.example/blog/gem1") == "https://gem.example/blog/gem1"
    assert address_to_cite("https://gem.example/blog/gem1", "https://www.gem.example/blog/gem1/") == "https://www.gem.example/blog/gem1/"
    assert address_to_cite("https://gem.example/blog/gem1", "https://login.example/start") == "https://gem.example/blog/gem1"
    assert address_to_cite("https://gem.example/", "https://ads.example/") == "https://gem.example/"


def test_a_release_list_with_dotted_dates_is_read():
    table = "| Version | Expected / Actual Date | Days |\n" + "\n".join(["| Gem 1.22 | 2024.01.31 / 2024.02.07 | 184 |", "| Gem 1.23 | 2024.07.31 / 2024.08.14 | 189 |", "| Gem 1.24 | 2025.01.31 / 2025.02.12 | 182 |", "| Gem 1.25 | 2025.07.31 / 2025.08.12 | 181 |"])
    assert series_asked("previous to newest Gem first stable feature series as of March 1 2025", [table]) == "1.23"
    assert series_asked("newest Gem first stable feature series as of March 1 2025", [table]) == "1.24"


def test_a_website_named_outright_is_the_site_to_search():
    assert named_site("newest Gem 3.x series gem-lang.org announcement") == "gem-lang.org"
    assert named_site("prices on www.gem.example.com today") == "gem.example.com"
    for q in ("Gem 3.x series announcement", "write to ann@gem.org about gems", "Gem.js 2.1 release notes", "Gem vs. Stone, 536 F.3d 72"):
        assert named_site(q) is None, q
