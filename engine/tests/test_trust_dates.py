from engine.clean import clean_html
from engine.contracts import FindRequest
from engine.trust import outdated_notice, page_date, trust_score
from .helpers import engine, page


def date_of(html): return page_date(html, clean_html(html))


def test_dates():
    assert date_of(page("", head='<meta property="article:modified_time" content="2026-03-02T10:00:00Z">')) == "2026-03-02"
    assert date_of(page("<p>Last updated: 4 March 2025</p>")) == "2025-03-04"
    assert date_of(page("<p>Updated March 4, 2025</p>")) == "2025-03-04"
    assert date_of(page("<p>Founded in 1999. See 12 May 2020 for the hearing.</p>")) is None


def test_future_date_is_not_used_as_the_page_date():
    assert date_of(page("<p>Effective 1 January 2999</p><p>Published 5 May 2024</p>")) == "2024-05-05"


def test_replaced_pages_are_spotted_and_ordinary_ones_are_not():
    assert outdated_notice(clean_html(page("<p>This page has been superseded by Ordinance 14.</p>")))
    assert not outdated_notice(clean_html(page("<p>We replaced the pump. The old one was noisy.</p>")))


def test_first_hand_beats_affiliate_list_and_small_blog_is_not_penalised():
    blog = trust_score("https://jo.example/q", clean_html(page("<p>We ran five queues for a month and measured them.</p>", "Five queues, one month")))[0]
    ads = trust_score("https://lists.example/q", clean_html(page("<p>We may earn a commission. Number one is QueueX.</p>", "Top 10 queues for 2026")))[0]
    plain = trust_score("https://jo.example/q", clean_html(page("<p>Notes on queues.</p>")))[0]
    assert blog > plain > ads and plain >= 0.5


async def test_copied_lists_sink_below_the_original_test_without_gemini():
    copy = "<p>The best job queue for small jobs is QueueX because it is fast, simple, reliable and loved by teams everywhere. We may earn a commission.</p>"
    pages = {f"https://l{i}.example/": page(copy, "Top 10 job queues") for i in range(3)}
    pages["https://jo.example/"] = page("<h1>We ran five job queues for a month</h1><p>We measured 10,000 small jobs a day. Job queue Plinth lost none.</p>", "We ran five job queues")
    e = engine(pages, {"*": list(pages)})
    got = await e.find(FindRequest(contract="agent-search/1", query="job queue for small jobs"))
    trust = {r["url"]: r["trust"] for r in got["results"]}
    assert trust["https://jo.example/"] > 0.7 and max(v for k, v in trust.items() if "l" in k.split("//")[1][:1]) < 0.4


def test_a_mirror_of_an_original_is_not_marked_down():
    doc = clean_html(page("<p>The court holds that there is no such right.</p>", "Doe v. Roe"))
    assert trust_score("https://cases.example/1", doc, copied=True)[0] == trust_score("https://cases.example/1", doc)[0]
