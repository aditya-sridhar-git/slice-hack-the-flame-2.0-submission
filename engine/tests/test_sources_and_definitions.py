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
