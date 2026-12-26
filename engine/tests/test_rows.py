import pytest

from engine.contracts import InspectRequest, OpenRequest
from engine.rank import rows_asked
from .helpers import engine

C = "agent-search/1"
SHEET = "x\n\n|  | 2021 | 2020 |\n| --- | --- | --- |\n" + "\n".join([
    "| ASSETS |  |  |", "| Current assets: |  |  |", "| Cash | 1,100 | 900 |", "| Inventories | 44 | 45 |", "| Total current assets | 5,100 | 4,900 |",
    "| Property, plant and equipment, net | 700 | 650 |", "| Goodwill | 12 | 13 |", "| Total assets | 9,000 | 8,000 |", "| Total liabilities | 4 | 5 |"])


def labels(query, title="Balance sheets", content=SHEET):
    lines = content.split("\n")[4:]
    return [lines[i].split("|")[1].strip() for i in rows_asked(query, title, content)]


def test_only_the_rows_named_with_the_heading_above():
    got = labels("Acme FY2021 10-K consolidated balance sheets inventories and total current assets")
    assert "Inventories" in got and "Total current assets" in got and "Current assets:" in got
    assert "Total assets" not in got and "Goodwill" not in got


def test_total_assets_is_not_total_current_assets():
    got = labels("Acme FY2021 10-K balance sheet total assets")
    assert "Total assets" in got and "Total current assets" not in got


def test_a_question_about_the_whole_table_gets_the_whole_table():
    assert labels("Acme balance sheet largest assets") == [] and labels("Acme balance sheet list all assets goodwill") == []


def test_a_row_named_differently_is_never_left_out():
    changed = SHEET.replace("| Inventories |", "| Merchandise inventories |")
    assert labels("Acme balance sheet inventories and total current assets", content=changed) == []


def medals():
    rows = "".join(f"<tr><td>{i}</td><td>{'Norland (NOR)' if i == 5 else 'Sudland (SUD)' if i == 70 else f'Nation{i}'}</td><td>{i}</td><td>{i + 1}</td><td>{i + 2}</td></tr>" for i in range(1, 90))
    return ("<html><head><title>1994 Winter Games medal table</title></head><body><h1>1994 Winter Games medal table</h1>" + "".join(f"<h2>Part {i}</h2><p>{'Words about the games. ' * 40}</p>" for i in range(4))
            + "<h2>Medal table</h2><table><tr><th>Rank</th><th>Nation</th><th>Gold</th><th>Silver</th><th>Bronze</th></tr>" + rows + "</table></body></html>")


async def test_two_far_rows_come_back_as_one_small_table():
    u = "https://a.example/medals"
    e = engine({u: medals()})
    q = "1994 Winter Games medal table Norland Sudland silver bronze"
    top = (await e.inspect(InspectRequest(contract=C, url=u, query=q)))["outline"][0]
    got = await e.open(OpenRequest(contract=C, url=u, slice_id=top["slice_id"]))
    assert "Norland (NOR) | 5 | 6 | 7" in got["content"] and "Sudland (SUD) | 70 | 71 | 72" in got["content"]
    assert got["kind"] == "table" and top["tokens"] < 150 and got["content"].count("| Rank |") == 1 and "Nation33" not in got["content"]


@pytest.mark.parametrize("tail", ["~9999", "~", "~1.x", "~-1"])
async def test_made_up_rows_are_not_found(tail):
    from engine.contracts import EngineError
    u = "https://a.example/medals"
    e = engine({u: medals()})
    doc = await e.load(u)
    table = next(s for s in doc.slices if s.kind == "table")
    with pytest.raises(EngineError):
        await e.open(OpenRequest(contract=C, url=u, slice_id=table.slice_id + tail))


def test_a_line_of_dates_is_not_a_row_of_figures():
    dated = SHEET.replace("|  | 2021 | 2020 |\n| --- | --- | --- |", "| (In millions) |  |  |\n| --- | --- | --- |\n| June 30, | 2021 | 2020 |")
    got = labels("Acme FY2021 10-K balance sheets total assets June 30, 2021", content=dated)
    assert "June 30," in got and "Total assets" in got and "Goodwill" not in got


def test_a_layout_table_is_cut_like_text():
    from engine.clean import Block
    from engine.slice import make_slices
    long = " ".join(f"The province grew by {i} people in that year." for i in range(400))
    parts = make_slices([Block("table", "Table", rows=[["Menu", long], ["Footer", "Contact"]])], "News")
    assert len(parts) > 5 and all(p.tokens < 360 for p in parts) and "grew by 399 people" in parts[-1].content and "Contact" in parts[-1].content


def test_an_event_with_its_year_has_its_own_article():
    from engine.search import event_article
    want = "https://en.wikipedia.org/wiki/1994_Island_Cup"
    assert event_article("1994 Island Cup final standings Norland") == want == event_article("goals by Norland at Island Cup 1994")
    assert event_article("population of Norland in 1994") is None and event_article("how to grow tomatoes") is None


def test_final_standings_under_another_name_and_never_one_group():
    from engine.rank import subject_tables
    head = "x\n\n| Pos | Team | W | D | L | GF | GA |\n| --- | --- | --- | --- | --- | --- | --- |\n"
    t = [(1, "Group stage > Group C", head + "| 1 | Norland | 3 | 0 | 0 | 9 | 2 |"), (2, "Statistics > Tournament ranking", head + "| 5 | Norland | 4 | 0 | 1 | 12 | 4 |")]
    assert subject_tables("2010 Island Cup final standings table Norland goals for", t, "2010 Island Cup") == [2]
    assert subject_tables("goals scored by Norland at the 2010 Island Cup", t, "2010 Island Cup") == [2]
    assert subject_tables("goals scored by Norland at the 2010 Island Cup", t[:1], "2010 Island Cup") == []


def test_parts_of_a_long_table_and_not_the_list_of_changes():
    from engine.rank import subject_tables
    head = "x\n\n| Rank | Nation | Gold | Silver | Bronze |\n| --- | --- | --- | --- | --- |\n"
    t = [(1, "Medal table", head + "| 5 | Norland | 3 | 8 | 1 |"), (2, "Medal table", head + "| 70 | Sudland | 0 | 1 | 1 |"), (3, "Changes in medal standings > Changes by country", head + "| 1 | Norland | +1 | -1 | 0 |\n| 2 | Sudland | +1 | -1 | 0 |")]
    assert subject_tables("1994 Winter Games medal table Norland Sudland", t, "1994 Winter Games medal table") == [1, 2]


async def test_the_contact_goes_to_wikipedia_only():
    import httpx
    from engine.fetch import Fetcher
    from .helpers import Web, public
    a, b = "https://en.wikipedia.org/wiki/A", "https://www.sec.gov/b"
    web = Web({a: httpx.Response(302, headers={"location": b}), b: "<p>ok</p>"})
    await Fetcher(httpx.AsyncClient(transport=httpx.MockTransport(web)), public, contact="https://a.example/us").get(a)
    assert ["a.example/us" in r.headers["user-agent"] for r in web.seen] == [True, False]
