from engine.clean import clean_html
from engine.facts import Fact
from engine.roles import standing_page
from engine.search import named_site, original_address, price_pages
from engine.standards import cited


def test_slightly_smaller_text_is_not_hidden_text():
    page = "<style>.k{font-variant:small-caps;font-size:0.9em;}.z{font-size:0;}.t{font-size:0.01em;}.r{font-size:.875rem}</style>"
    text = clean_html(page + "<p>A proxy <span class='k'>MUST NOT</span> change it.<span class='z'> gone</span><span class='t'> tiny</span> <span class='r'>kept</span></p>").text
    assert "MUST NOT change it." in text and "kept" in text
    assert "gone" not in text and "tiny" not in text


def test_powers_are_not_glued_to_their_base():
    text = clean_html("<p>between 2<sup>14</sup> (16,384) and 10<sup>-3</sup>, 500<sup>1</sup> items, 10<sup><a href='#n'>2</a></sup></p>").text
    assert "2^14 (16,384)" in text and "10^-3" in text and "5001 items" in text and "10^2" not in text


def test_a_standard_described_without_its_number_is_found():
    titles = ["PEP 9001 - Gem syntax", "What PEP 9001 changed", "Gem 3.12 news", "PEP 12 template"]
    assert cited(titles, ["https://a.example"] * 4).url == "https://peps.python.org/pep-9001/"
    assert cited(["PEP 1", "PEP 2", "PEP 1", "PEP 2"], [""] * 4) is None
    assert cited(["PEP 1 and PEP 2"], [""]) is None


def test_the_number_of_accepted_papers():
    fact = Fact("Gem conference proceedings front matter: papers accepted at the main conference")
    assert fact.states("In total, there are 1,699 papers accepted to the Main Conference.")
    assert not fact.states("The 2026 papers accepted were strong.") and not fact.states("She has 1,200 citations.")


def test_the_article_behind_its_data_address():
    assert original_address("https://en.wikipedia.org/api/rest_v1/page/summary/Gem_City") == "https://en.wikipedia.org/wiki/Gem_City"


def test_the_site_of_the_body_a_question_names():
    assert named_site("Old fort dedication year National Park Service history") == "nps.gov"
    assert named_site("Nobel physics co-laureate birth") == "nobelprize.org" and named_site("Gem Service launch year") is None


def test_the_price_page_of_a_product():
    assert price_pages("Acme Cloud Run review", ["https://docs.cloud.acme.com/run/docs/quotas", "https://other.example/run/x"], "cloud.acme.com") == ["https://cloud.acme.com/run/pricing"]


def test_the_page_a_role_always_asks_for():
    assert standing_page("finance", "Acme Run review", "https://acme.com/run/pricing/")
    assert standing_page("engineering", "Acme Run review", "https://docs.acme.com/run/quotas") and standing_page("engineering", "Acme Run", "https://acme.com/run/platform/limits/index.md")
    assert not standing_page("finance", "Acme Run review", "https://acme.com/queues/pricing") and not standing_page("security", "Acme Run", "https://acme.com/run/pricing")
