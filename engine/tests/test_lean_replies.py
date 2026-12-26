"""Short replies: only the rows asked about, and tables found even when they arrive as plain lines."""
from engine.rank import flat_table, subject_rows, whole_table
from engine.service import Engine, TICKET
from engine.slice import Slice

NAMES = ["Norway", "Sweden", "Kenya", "Peru", "Chile", "Japan", "Ghana", "Nepal", "Cuba", "Egypt", "Spain", "Italy", "Fiji", "Tonga", "Samoa", "Qatar", "Oman", "Iraq"]


def table() -> Slice:
    rows = [f"| {i + 1} | {n} | {i} | {i + 2} | {i + 5} |" for i, n in enumerate(NAMES)]
    return Slice("abc", "table", "Games > Medal table", "\n".join(["Games > Medal table", "", "| Rank | Nation | Gold | Silver | Total |", "| --- | --- | --- | --- | --- |", *rows]), 400, False)


def test_only_the_rows_asked_about_word_for_word():
    s = table()
    rows = subject_rows("1964 Games medal table Kenya Japan silver", s.title, s.content, "1964 Games")
    short = Engine._rows(s, rows)
    assert "| 3 | Kenya | 2 | 4 | 7 |" in short.content and "| 6 | Japan | 5 | 7 | 10 |" in short.content
    assert "| Rank | Nation |" in short.content and "Peru" not in short.content and "16 other rows left out" in short.content


def test_rows_that_do_not_exist_are_refused():
    assert Engine._rows(table(), [0]) is None
    assert Engine._rows(table(), [500]) is None
    assert Engine._rows(table(), []) is None


def test_search_for_the_whole_table_leaves_out_the_row():
    assert whole_table("1964 Example Games medal table Kenya silver medals") == "1964 Example Games medal table"
    assert whole_table("2006 New Zealand census population by region Otago change") == "2006 New Zealand census population by region"
    for same in ("Kenya medal table 1964 Example Games", "house designed by famous architect in 1964", "who wrote the novel"):
        assert whole_table(same) == same


def test_a_table_that_arrived_as_plain_lines():
    flat = "Rank Region Population 2006 Population 2001 Change\n" + "\n".join(f"{i + 1} {n} 1,0{i + 10} 9{i + 10} +{i + 3} 4.{i}%" for i, n in enumerate(NAMES[:8]))
    q = "2006 census population by region Kenya change"
    assert flat_table(q, [(0, "Intro", "Kenya is a region."), (1, "Results", flat)], "2006 census") == 1
    assert flat_table(q, [(1, "Results", flat)], "2011 count") == 1  # the year is in the column names
    assert flat_table(q.replace("Kenya", "Bolivia"), [(1, "Results", flat)], "2006 census") is None


def test_tickets_are_not_announcements():
    assert TICKET.search("https://example.org/issue/123") and TICKET.search("https://github.com/a/b/pull/9")
    assert not TICKET.search("https://example.org/blog/release-2")
