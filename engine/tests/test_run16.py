from engine.clean import clean_html
from engine.facts import birthplace, born_in, series_asked
from engine.roles import figures, standing_page, with_figures
from engine.search import english_edition, original_address
from engine.slice import Slice


def make(i, kind, title, body, n=100):
    return Slice(f"s{i}", kind, title, f"{title}\n\n{body}", n, False)


PRICES = [
    make(0, "section", "Acme Run pricing", "You pay only for what you use."),
    make(1, "table", "Pricing > Services", "| Resource | Price |\n| --- | --- |\n| CPU | $0.000018 |\n| Memory | $0.000002 |"),
    make(2, "section", "Regional tiers", "- north1\n- south1"),
    make(3, "section", "Pricing > Example 1", "Compute is $0.0000166667 per GB-s and requests are $0.20 per million."),
]


def test_a_price_list_is_not_left_out_for_finance():
    assert with_figures("finance", PRICES, [0, 2], [0, 2, 3, 1])[0] == 1
    assert with_figures("finance", PRICES, [1, 0], [0, 1, 2, 3])[0] == 1
    assert with_figures("security", PRICES, [0, 2], [0, 2, 3, 1]) == [0, 2]


def test_an_example_gives_the_price_when_the_list_could_not_be_read():
    page = [s for s in PRICES if s.kind != "table"]
    assert with_figures("finance", page, [0, 1], [0, 1, 2])[0] == 2


def test_the_limits_go_before_how_to_raise_them():
    page = [make(0, "section", "Quotas > How to increase quota", "Go to the page. Enter 1 value. Click Done."),
            make(1, "table", "Quotas > Request limits", "| What | Limit |\n| --- | --- |\n| Concurrent requests | 1000 |\n| Timeout | 60 minutes |")]
    assert with_figures("engineering", page, [0], [0, 1]) == [1, 0]
    assert figures("engineering", page[0].title, page[0].content, "section") == 0


def test_the_general_limits_page_and_not_one_setting():
    assert standing_page("engineering", "Acme Run review", "https://docs.acme.com/run/quotas")
    assert not standing_page("engineering", "Acme Run review", "https://docs.acme.com/run/docs/configuring/max-instances-limits")


def test_the_place_a_question_names():
    assert birthplace("Gem prize physics London born laureate birth year") == "London" and birthplace("year she was born") == "" and birthplace("Gem prize Scottish born laureate") == ""
    assert born_in("London", "Ann Gem\nBorn: 13 February 1910, London, United Kingdom") and not born_in("London", "Born: 23 May 1908, Madison, WI, USA\n" + "x" * 200 + " London")


def test_an_old_list_does_not_outvote_newer_ones():
    old = "Gem 1.16 2021-02-16\nGem 1.17 2021-08-16"
    new = "Gem 1.23 2024-08-13\nGem 1.24 2025-02-11"
    assert series_asked("newest Gem first stable feature series as of March 1 2025", [old, old, old, new, new]) == "1.24"
    stale = "Gem 1.15 2020-08-11\nGem 1.16 2021-02-16\nGem 1.17 2021-08-16\nGem 1.18 2022-03-15"
    assert series_asked("newest Gem first stable feature series as of March 1 2025", [stale]) is None
    assert series_asked("newest Gem first stable feature series as of June 1 2022", [stale]) == "1.18"


def test_a_long_drop_down_is_not_text():
    options = "".join(f"<li role='option'>Region {n}</li>" for n in range(12))
    text = clean_html(f"<main><p>Free tier: 240,000 seconds.</p><ul role='listbox'>{options}</ul><p>After.</p></main>").text
    assert "240,000" in text and "After." in text and "Region 3" not in text


def test_a_translated_page_has_an_english_one():
    assert english_edition("https://learn.microsoft.com/hr-hr/azure/x") == "https://learn.microsoft.com/en-us/azure/x"
    assert english_edition("https://docs.example.org/pt-br/5.2/x/") == "https://docs.example.org/en/5.2/x/"


def test_the_page_behind_its_raw_text():
    assert original_address("https://developers.acme.com/run/limits/index.md") == "https://developers.acme.com/run/limits/"
    assert original_address("https://docs.aws.amazon.com/gem/latest/dg/limits.md") == "https://docs.aws.amazon.com/gem/latest/dg/limits.html"
    assert original_address("https://github.com/a/b/blob/main/README.md") == "https://github.com/a/b/blob/main/README.md"
