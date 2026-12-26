"""The passage that defines a setting, and pages that should not be the first to cite."""
from engine.fetch import Fetched
from engine.needs import by_facts, job_of
from engine.rank import defines
from engine.search import original_address, poor_source
from engine.service import build_doc

FRAME = ("4.2 Frame Size", "4.2 Frame Size\n\nThe size of a payload is limited by the MAX_WIDGET_SIZE setting.\nThis can be 1 to 9.")
ENTRY = ("6.5 Defined Settings", "6.5 Defined Settings\n\nMAX_WIDGET_COUNT (0x04):\nThe number of widgets. The initial value is 7.\nMAX_WIDGET_SIZE (0x05):\nThe largest widget. The initial value is 16.")


def test_opens_the_entry_that_defines_a_setting():
    assert defines("definition of MAX_WIDGET_SIZE", [FRAME, ENTRY]) == 1
    assert defines("what does maxWidgetSize do", [("Usage", "Set maxWidgetSize in the file."), ("maxWidgetSize", "maxWidgetSize\n\nHow large a widget may be.")]) == 1
    assert defines("definition of MAX_WIDGET_SIZE", [FRAME]) is None  # Only used there.
    assert defines("largest widget size", [FRAME, ENTRY]) is None
    assert defines("MAX_WIDGET_SIZE or MAX_WIDGET_COUNT", [FRAME, ENTRY]) is None  # Two names: the ranking decides.


def test_posts_and_raw_data_are_poor_sources():
    assert poor_source("https://www.instagram.com/reel/abc") and poor_source("https://api.example.org/2.1/prize/1972") and poor_source("https://x.com/a/status/1")
    assert not poor_source("https://www.example.org/prize/1972") and not poor_source("https://netflix.com/title") and not poor_source("https://api.example.org/docs/limits", "API reference")


def test_registry_copies_and_language_links_lead_to_the_page_itself():
    assert original_address("https://www.iana.org/assignments/widget-codes/widget-codes.txt") == "https://www.iana.org/assignments/widget-codes"
    assert original_address("https://en.wikipedia.org/wiki/de:Berlin") == "https://de.wikipedia.org/wiki/Berlin"
    assert original_address("https://en.wikipedia.org/wiki/Talk:Berlin") == "https://en.wikipedia.org/wiki/Talk:Berlin"


def test_a_trial_copy_is_cited_at_the_address_it_names():
    page = '<html><head><title>Prices</title><link rel="canonical" href="https://acme.com{}"></head><body><h1>Prices</h1><p>A run costs $2 a month.</p></body></html>'
    at = lambda url, says: build_doc(Fetched(url, 200, "text/html", page.format(says))).url
    assert at("https://acme.com/s/server-side-test/b/run/pricing/", "/run/pricing/") == "https://acme.com/run/pricing/"
    assert at("https://acme.com/docs/9.1/types/", "/docs/18/types/") == "https://acme.com/docs/9.1/types/"  # An older manual is another page.
    assert at("https://acme.com/s/server-side-test/b/run/pricing/", "/") == "https://acme.com/s/server-side-test/b/run/pricing/"


def test_for_security_own_keys_in_the_manual_outweigh_a_line_on_isolation():
    weights = job_of("security").weights
    worth = lambda page, fact: 1.4 if page == 1 else 1.0
    assert by_facts({0: {0: 1.0}, 1: {1: 1.0}}, worth, weights)[0][0] == 1
    assert by_facts({0: {0: 1.0, 1: 0.8}, 1: {1: 1.0}}, worth, weights)[0][0] == 0  # A page with both still leads.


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


def test_a_passage_on_what_two_alike_ones_leave_out_joins_them():
    from engine.rank import adds_what_is_missing
    page = [("7.7 Proxies", "A proxy may change a message."), ("7.7 Proxies", "A proxy must not change the path."), ("15.3 Status 203", "The proxy changed it; later cache validation may be limited."), ("9 Other", "Nothing here.")]
    assert adds_what_is_missing("proxy change cache validation", page, [0, 1], [0, 1, 2, 3]) == 2
    assert adds_what_is_missing("proxy change cache validation", page, [0, 2], [0, 2, 1, 3]) is None  # Already two different sections.
    assert adds_what_is_missing("proxy change message path", page, [0, 1], [0, 1, 2, 3]) is None


def test_the_page_written_for_this_reader():
    from engine.rank import made_for
    assert made_for("flood rescue coordinator", "Our boats serve flood rescue teams.") == 3
    assert made_for("flood rescue coordinator", "A coordinator is a person.") == 0


def test_a_page_on_a_variant_gives_way_to_the_product_itself():
    from engine.needs import on_a_variant, source_worth
    of = lambda title: source_worth("security", "Acme Run", "https://docs.acme.com/run/x", title, True)
    assert on_a_variant("Acme Run", "https://docs.acme.com/run/x", "Encryption for Web Widgets - Acme Run")
    assert of("Encryption for Web Widgets - Acme Run") < of("Encryption for Acme Run - Acme Run")
    assert not on_a_variant("Acme Run", "https://docs.acme.com/run/x", "Limits - Acme Run")


async def test_a_role_answer_starts_with_what_the_job_checks_first():
    from engine.service import Engine
    from engine.slice import Slice
    page = [Slice(str(i), "section", f"T{i}", f"T{i}\n\ntext {i}", 5, False) for i in range(3)]
    assert Engine._bundle([page[2], page[0]], page, 1300, as_picked=True).slice_id == "2+0"
    assert Engine._bundle([page[2], page[0]], page, 1300).slice_id == "0+2"


def test_a_product_kept_under_two_names_is_found_under_both():
    from engine.needs import maker_hosts
    from engine.search import Hit
    hits = [Hit("https://builder.gem.com/a"), Hit("https://docs.gem.bigco.com/run/security"), Hit("https://gem.someblog.net.example/x"), Hit("https://news.example.org/gem")]
    found = maker_hosts("Gem Run review", hits)
    assert "docs.gem.bigco.com" in found and "builder.gem.com" in found and "news.example.org" not in found
