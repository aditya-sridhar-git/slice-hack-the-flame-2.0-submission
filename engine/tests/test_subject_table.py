from engine.contracts import InspectRequest
from engine.rank import subject_table
from engine.search import Hit
from engine.service import PUBLISHED
from .helpers import engine

HEAD = "x\n\n| Rank | Nation | Gold | Silver | Bronze |\n| --- | --- | --- | --- | --- |\n"
Q = "Oslo 1994 Winter Games overall medal table Norland bronze medals"


def test_the_table_with_a_row_for_the_subject():
    t = [(3, "1994 Winter Games medal table > Medal table", HEAD + "| 1 | Sudland | 9 | 4 | 7 |\n| 2 | Norland | 3 | 8 | 1 |")]
    assert subject_table(Q, t, "1994 Winter Games medal table") == 3


def test_a_page_about_the_subject_does_not_hold_the_full_table():
    t = [(1, "Medals by sport", HEAD + "| 1 | Skiing | 2 | 5 | 1 |\n| 2 | Skating | 1 | 3 | 0 |")]
    assert subject_table(Q, t, "Norland at the 1994 Winter Games") is None


def test_the_same_table_of_another_year_does_not_count():
    t = [(1, "1998 Winter Games medal table", HEAD + "| 2 | Norland | 3 | 8 | 1 |")]
    assert subject_table(Q, t, "1998 Winter Games") is None


async def test_the_first_part_of_a_page_is_used_when_the_page_cannot_be_opened():
    u = "https://a.example/games"
    e = engine({u: (403, "no")}, {"*": []})
    await e._from_search(Hit(u, "Games", "s", None, "# Games\n\nNorland won eight silver medals.\n\n" + "More words here. " * 700))
    assert not e.docs
    out = await e.inspect(InspectRequest(contract="agent-search/1", url=u, query="Norland silver medals"))
    assert out["outline"] and "first part" in str(out["warnings"])


def test_a_birth_year_has_no_official_publisher():
    assert PUBLISHED.search("newest Widget release official notes") and not PUBLISHED.search("architect of the glass tower birth year")


FULL = "| Rank | Nation | Gold | Silver | Bronze |\n|---|---|---|---|---|\n| 1 | Sudland | 9 | 4 | 7 |\n| 2 | Norland | 3 | 8 | 1 |\n"
CHANGES = "## Changes in medal standings\n\n| Nation | Gold | Silver | Bronze |\n|---|---|---|---|\n| Norland | +1 | -1 | 0 |\n"


def test_a_table_name_in_its_first_row_is_its_title_and_a_legend_is_not():
    from engine.fetch import Fetched
    from engine.service import build_doc
    text = "# 1994 Games\n\n## Results\n\n‡ Changes in standings (see below)\n\n* Host nation (Norland)\n\n| Medal table \\[18] | | | | |\n" + "\n".join(FULL.split("\n")[1:2] + FULL.split("\n")[:1] + FULL.split("\n")[2:]) + "\n\n## More\n\n" + "Other words about the games. " * 200
    s = next(s for s in build_doc(Fetched("https://a.example/", 200, "text/markdown", text)).slices if s.kind == "table")
    assert s.title.endswith("Medal table") and "Host" not in s.title and "| Rank | Nation |\n" not in s.content and "| Rank | Nation | Gold" in s.content


def test_a_table_without_the_row_gives_way_to_one_that_has_it():
    from engine.rank import named_tables
    t = [(1, "1994 Winter Games overall medal table", "x\n\n| Part of a series | Games | Sports |\n| --- | --- | --- |\n| Skiing | Skating | Curling |"), (2, "1994 Winter Games medal table", HEAD + "| 2 | Norland | 3 | 8 | 1 |")]
    assert named_tables(Q, t, "1994 Winter Games")[0] == 2


async def test_inspect_takes_the_reading_of_the_page_that_kept_the_table():
    u, title = "https://a.example/medals", "1994 Winter Games medal table"
    e = engine({u: f"<html><head><title>{title}</title></head><body><h1>{title}</h1><p>{'Words about the games. ' * 40}</p><h2>Changes in medal standings</h2>"
                   "<table><tr><th>Nation</th><th>Gold</th><th>Silver</th><th>Bronze</th></tr><tr><td>Norland</td><td>+1</td><td>-1</td><td>0</td></tr></table></body></html>"}, {"*": []})
    await e._from_search(Hit(u, title, "s", None, f"# {title}\n\n## Medal table\n\n{FULL}\n\n" + "More words here. " * 700))
    from engine.contracts import OpenRequest
    top = (await e.inspect(InspectRequest(contract="agent-search/1", url=u, query=Q)))["outline"][0]
    got = await e.open(OpenRequest(contract="agent-search/1", url=u, slice_id=top["slice_id"]))
    assert "| 2 | Norland | 3 | 8 | 1 |" in got["content"]


def test_a_fact_box_does_not_hide_the_table():
    from engine.rank import named_tables
    box = "x\n\n| Location | Oslo |\n| --- | --- |\n| Most medals | Sudland (20) |"
    t = [(1, "1994 Winter Games medal table > 1994 Winter Games medals", box), (2, "1994 Winter Games medal table > Medal table", HEAD + "| 2 | Norland | 3 | 8 | 1 |")]
    assert named_tables(Q, t, "1994 Winter Games medal table") == [2]


async def test_one_article_under_two_addresses_is_one_result():
    from engine.contracts import FindRequest
    page = "<html><head><title>Norland Games</title></head><body><h1>Norland Games</h1><p>" + " ".join(f"Norland fact number {i} about the winter games." for i in range(60)) + "{}</p></body></html>"
    urls = ["https://a.example/wiki/Games_1994", "https://a.example/wiki/1994_Games", "https://b.example/other"]
    e = engine({urls[0]: page.format(" Seen today."), urls[1]: page.format(" Seen again."), urls[2]: "<p>Another page about Norland winter games history and hotels.</p>"}, {"*": [Hit(u, "Norland Games") for u in urls]})
    got = [r["url"] for r in (await e.find(FindRequest(contract="agent-search/1", query="Norland winter games facts")))["results"]]
    assert len([u for u in got if "a.example" in u]) == 1 and len(got) == 2


def test_a_group_table_is_not_the_final_standings():
    row = "x\n\n| Pos | Team | W | D | L |\n| --- | --- | --- | --- | --- |\n| 1 | Norland | 2 | 1 | 0 |"
    q = "2010 Island Cup final standings table Norland goals against"
    assert subject_table(q, [(1, "Results and group standings", row)], "2010 Island Cup") is None
    assert subject_table(q, [(1, "Final standings", row)], "2010 Island Cup") == 1
