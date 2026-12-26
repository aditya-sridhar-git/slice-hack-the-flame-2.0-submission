"""The right yearly edition or release first, and the right rows of a table."""
import asyncio
import time

from engine.contracts import FindRequest
from engine.fetch import Fetched
from engine.search import Hit, is_preview
from engine.service import build_doc
from .helpers import LONG, engine, page


def test_the_edition_before_the_newest_is_not_the_newest():
    from engine.facts import edition_wanted
    assert edition_wanted("front matter of the edition before the most recent", "", [2026, 2025]) == 2025
    assert edition_wanted("most recent proceedings front matter", "", [2025, 2026]) == 2026
    assert edition_wanted("front matter of the edition before the most recent", "XYZ 2024 proceedings", [2026, 2025]) == 2024
    assert edition_wanted("XYZ 2023 proceedings", "", [2026, 2023]) == 2023
    assert edition_wanted("XYZ proceedings front matter", "", [2026, 2023]) is None


def test_talk_pages_are_not_articles():
    from engine.search import behind_the_scenes
    assert behind_the_scenes("https://en.wikipedia.org/wiki/Talk:2004_Games_medal_table") and behind_the_scenes("https://en.wikipedia.org/wiki/User_talk:Ann")
    assert not behind_the_scenes("https://en.wikipedia.org/wiki/2004_Games_medal_table") and not behind_the_scenes("https://en.wikipedia.org/wiki/Talk_radio")
    assert not behind_the_scenes("https://en.wikipedia.org/wiki/Help:_A_Novel") and not behind_the_scenes("https://acme.com/wiki/Talk:Run")


def test_rows_whose_figures_carry_a_unit_can_be_picked():
    from engine.rank import rows_asked
    table = "Widget types\n\n| Name | Storage Size | Range |\n| --- | --- | --- |\n| small | 2 bytes | up to 9 |\n| broad | 4 bytes | 6 decimal digits precision |\n| twin broad | 8 bytes | 15 decimal digits precision |\n| endless | variable | no limit |"
    assert rows_asked("widget types storage size range broad twin broad", "Widget types", table)[-2:] == [1, 2]


def test_the_ending_of_an_address_does_not_make_it_a_preview():
    assert not is_preview("go.dev") and not is_preview("web.dev") and not is_preview("acme.com")
    assert is_preview("preview.acme.com") and is_preview("docs-staging.acme.com") and is_preview("dev.acme.com")


def test_data_that_does_not_parse_is_still_a_page():
    assert "widget" in build_doc(Fetched("https://acme.com/a.json", 200, "application/json", '{"widget": ')).text


async def test_the_makers_own_release_page_leads_also_when_it_is_slow():
    own, other = "https://www.widgetlang.org/en/news/2025/12/25/widgetlang-4-0-0-released/", "https://news.example/widgetlang"
    text = f"<p>Widgetlang 4.0.0 was released on December 25, 2025.</p><p>{LONG}</p>"
    e = engine({own: page(f"<h1>Widgetlang 4.0.0 Released</h1>{text}", "Widgetlang 4.0.0 Released"),
                other: page(f"<h1>Widgetlang 4.0.0 is out</h1>{text}", "Widgetlang 4.0.0 is out")}, {"*": [Hit(other, "Widgetlang 4.0.0 is out", "Widgetlang 4.0.0 was released."), Hit(own, "Widgetlang 4.0.0 Released", "We are pleased to announce it.")]})
    get = e.fetcher.get

    async def slowly(url, *a, **k):
        if "widgetlang.org" in url:
            await asyncio.sleep(30)
        return await get(url, *a, **k)
    e.fetcher.get = slowly
    got = (await e.find(FindRequest(contract="agent-search/1", query="Widgetlang 4.0.0 release date"), end=time.monotonic() + 9))["results"]
    assert got[0]["url"] == own


def test_an_address_that_says_released_names_its_version():
    from engine.facts import about_version
    news = "https://www.widgetlang.org/en/news/2025/12/25/widgetlang-"
    assert about_version("4.0", "", news + "4-0-0-released/") == about_version("4.0.0", "", news + "4-0-0-released.md") == 0
    assert about_version("4.0", "", news + "4-0-3-released/") == about_version("4.0", "", news + "4-0-0-rc1-released/") == 2


async def test_the_edition_before_the_newest_is_found_without_a_model():
    new, old = "https://a.example/2025.gem-long.0.pdf", "https://a.example/2024.gem-long.0.pdf"
    body = lambda y: page(f"<h1>Gem {y}</h1><p>Proceedings of the Gem conference {y}. We accepted {y} papers at the main conference.</p><p>{LONG}</p>", f"Gem {y} Proceedings of the Conference")
    e = engine({new: body(2025), old: body(2024)}, {"*": [Hit(new, "Gem 2025 Proceedings of the Conference", "Front matter of the Gem conference.")]})
    got = (await e.find(FindRequest(contract="agent-search/1", query="Gem main conference proceedings front matter of the edition before the most recent: papers accepted"), end=time.monotonic() + 9))["results"]
    assert got[0]["url"] == old


def test_the_long_term_series_are_read_from_a_list_that_marks_them():
    from engine.facts import product_of, series_asked
    rows = """| 6.1 | Aug 5, 2026 |
| 6.0 | Dec 3, 2025 |
| 5.2 (LTS) | Apr 2, 2025 | 5.2.20 Dec 2, 2026 | Apr 30, 2028 |
| 5.1 | Aug 7, 2024 |
| 4.2 (LTS) | Apr 3, 2023 | 4.2.30 Apr 7, 2026 | Apr 30, 2026 |
| 3.2 (LTS) | Apr 6, 2021 |
| 6.2 (LTS) | Apr 7, 2027 |"""
    assert series_asked("Gem latest LTS series as of December 31, 2025", [rows]) == "5.2"
    assert series_asked("Gem previous to latest LTS series as of December 31, 2025", [rows]) == "4.2"
    assert series_asked("Gem latest LTS series as of December 31, 2025", ["| 6.0 | Dec 3, 2025 |\n| 5.2 | Apr 2, 2025 |"]) is None
    assert product_of("Gem DB previous to latest LTS series as of December 31, 2025") == product_of("newest Gem DB LTS series") == "Gem DB"
