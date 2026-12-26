from engine.contracts import FindRequest, InspectRequest
from engine.facts import Fact, about_version, one_version
from engine.roles import INDIRECT
from engine.search import Hit
from .helpers import LONG, FakeLLM, engine, page

C = "agent-search/1"


def test_births_are_recognised_in_their_usual_forms():
    f = Fact("birth year of the architect of the glass tower")
    for t in ("Ann Oak FAIA (April 26, 1917 \u2013 May 16, 2019) was an architect.", "Born: December 15, 1832, Dijon", "| Born | April 26, 1917 |", "John Elm (1806 - 1869) was born abroad.",
              "October 19, 1910 Born in Lahore; he was born in Lahore in 1910", "Simon Ash (born 1776, Mapletown)"):
        assert f.states(t), t
    assert not f.states("The tower was built in 1988 and opened in 1989.") and not f.states("The war (1939-1945 campaign) born of anger.")


def test_years_of_events():
    assert Fact("Glass Museum opened year").states("The museum was officially opened in December 1986.")
    assert Fact("Star Telescope launch year").states("Type\nTelescope\nLaunch\nAug. 25, 2003")
    assert not Fact("Statue dedication year").states("The anniversary is celebrated each October 28th. Last updated: December 30, 2024")
    assert not Fact("how to open a jar") and not Fact("Acme 10-K total assets 2021")


def test_the_page_of_one_version():
    assert about_version("1.24", "Go 1.24 is released!", "https://go.dev/blog/go1.24") == 0
    assert about_version("3.50", "SQLite Release 3.50.0 On 2025-05-29", "https://a.example/3_50_0.html") == 0 and about_version("3.50.0", "x 3.50.1", "https://a.example/") == 2
    assert about_version("3.4.0", "Ruby 3.4.0 rc1 Released", "https://a.example/") == 2 and about_version("3.4", "Release history", "https://a.example/all") == 1
    assert one_version("Go 1.24 release date") == "1.24" and one_version("Go 1.24 or 1.23") is None


def test_people_described_by_their_work_are_worked_out():
    for q in ("biography birth year of the original River Bridge designer", "birth year of the architect who designed the Glass Pyramid"):
        assert INDIRECT.search(q)


async def test_the_biography_comes_first_and_opens_at_the_birth():
    a, b = "https://a.example/bridge", "https://b.example/person"
    pages = {a: page(f"<h1>River Bridge</h1><p>The River Bridge was designed by Ann Oak, its original designer. {LONG}</p><h2>Design</h2><p>The designer of the River Bridge had a biography. {LONG}</p>", "River Bridge"),
             b: page(f"<h1>Ann Oak</h1><p>Ann Oak (April 26, 1817 \u2013 May 16, 1899) was an engineer.</p><h2>Career</h2><p>{LONG}</p><h2>River Bridge</h2><p>Original designer of the River Bridge, biography, birth of an idea. {LONG}</p><h2>Later</h2><p>{LONG}</p>", "Ann Oak")}
    e = engine(pages, {"*": [Hit(a, "River Bridge"), Hit(b, "Ann Oak")]})
    q = "biography birth year of the original River Bridge designer"
    assert (await e.find(FindRequest(contract=C, query=q)))["results"][0]["url"] == b
    top = (await e.inspect(InspectRequest(contract=C, url=b, query=q)))["outline"][0]
    doc = await e.load(b)
    assert "April 26, 1817" in e._pick(doc, top["slice_id"]).content


def test_the_newest_series_on_a_day_comes_from_the_dates():
    from engine.facts import series_asked
    table = "| 3.5.0 | 2025-12-25 |\n| 3.4.1 | 2025-01-05 |\n| 3.4.0 | 2024-12-25 |\n| 3.4.0-rc1 | 2024-12-12 |\n| 3.3.0 | 2023-12-25 |\n| 2.7.0 | 2019-12-25 |"
    q = "newest Gem 3.x initial stable series release as of January 31 2025"
    assert series_asked(q, [table]) == "3.4" and series_asked("previous to " + q, [table]) == "3.3"
    assert series_asked("newest Gem 3.x series", [table], "2026-01-01") == "3.5"
    assert series_asked("newest Gem LTS series as of January 31 2025", [table]) is None and series_asked(q, ["| 3.4.0 | 2024-12-25 |\n| 3.1.0 | 2021-12-25 |"]) is None
    assert series_asked("newest Gem series as of March 1 2025", ["gem1.24.0 (released 2025-02-11)\ngem1.23.0 (released 2024-08-13)\ngem1.25.0 (released 2025-08-12)"]) == "1.24"


def test_the_twin_page_of_another_version():
    from engine.facts import same_page_of
    assert same_page_of("1.24", ["https://a.example/blog/gem1.23", "https://a.example/2024/gem-1.23"]) == ["https://a.example/blog/gem1.24"]
    assert same_page_of("3.50.0", ["https://a.example/3_49_0.html"]) == ["https://a.example/3_50_0.html"]


def test_a_reference_article_must_be_about_the_subject():
    from engine.facts import names_subject, product_of
    assert names_subject("Ann B. Oak - Wikipedia", "Ann Oak, designer of the bridge: birth year") and not names_subject("Tom Elm - Wikipedia", "Ann Oak: birth year")
    assert names_subject("Glass Bridge", "Glass Bridge opening year") and not names_subject("Ann Oak", "")
    assert product_of("previous to newest Acme DB 3.x minor series as of June 1 2025") == "Acme DB" and product_of("newest Gem first stable feature series") == "Gem"


async def test_a_release_list_settles_the_version_without_a_model():
    old, new, log = "https://gem.example/blog/gem1.23", "https://gem.example/blog/gem1.24", "https://gem.example/history"
    pages = {old: page(f"<h1>Gem 1.23 is released</h1><p>13 August 2024</p><p>{LONG}</p>", "Gem 1.23 is released"),
             new: page(f"<h1>Gem 1.24 is released</h1><p>11 February 2025</p><p>{LONG}</p>", "Gem 1.24 is released"),
             log: page("<h1>History</h1><p>gem1.25.0 (released 2025-08-12)</p><p>gem1.24.0 (released 2025-02-11)</p><p>gem1.23.0 (released 2024-08-13)</p>" + f"<p>{LONG}</p>", "Release history")}
    e = engine(pages, {"*": [Hit(log, "Release history"), Hit(old, "Gem 1.23 is released")]})
    q = "newest Gem first stable feature series release as of March 1 2025 official blog"
    assert (await e.find(FindRequest(contract=C, query=q)))["results"][0]["url"] == new
    assert (await e.find(FindRequest(contract=C, query="previous to " + q)))["results"][0]["url"] == old


def test_release_lists_in_other_layouts():
    from engine.facts import series_asked
    q = "newest Gem 8.x minor series initial release as of June 1 2024"
    assert series_asked(q, ["8.4.0\nReleased: 21 Nov 2024\n8.3.0\nReleased: 23 Nov 2023\n8.2.0\nReleased: 08 Dec 2022"]) == "8.3"
    assert series_asked(q, ["| 8.4 | 21 November 2024 | 31 December 2028 |\n| 8.3 | 23 November 2023 | 31 December 2027 |\n| 8.2 | 8 December 2022 | 31 December 2026 |"]) == "8.3"


def test_a_stub_page_leads_to_the_real_one():
    from engine.fetch import forwards_to
    stub = lambda to: f'<html><head><meta http-equiv="refresh" content="0; url={to}"></head><body>Click here</body></html>'
    u = "https://a.example/post"
    assert forwards_to(u, stub("/post/")) == "https://a.example/post/" and forwards_to(u, stub("https://a.example/new?a=1&amp;b=2")) == "https://a.example/new?a=1&b=2"
    assert forwards_to(u, stub(u)) is None and forwards_to(u, stub("https://other.example/")) is None and forwards_to(u, stub("/post/") + "x" * 5000) is None
    assert forwards_to(u, '<meta http-equiv="refresh" content="300">') is None


async def test_a_stub_page_is_followed():
    e = engine({"https://a.example/post": page("Click here", "Redirect", '<meta http-equiv="refresh" content="0; url=/post/">'), "https://a.example/post/": page(f"<h1>Real</h1><p>{LONG}</p>", "Real page")})
    assert (await e.load("https://a.example/post")).title == "Real page"


def test_one_odd_release_list_does_not_outvote_the_others():
    from engine.facts import series_asked
    good, odd = "8.3.0 | 2023-11-23\n8.2.0 | 2022-12-08", "8.4.0 | 2024-01-01\n8.3.0 | 2023-11-23"
    q = "newest Gem 8.x series as of June 1 2024"
    assert series_asked(q, [good, odd, good]) == "8.3" and series_asked(q, [good, odd]) is None
