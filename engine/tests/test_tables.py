from engine.clean import Block
from engine.roles import INDIRECT
from engine.slice import excerpt, make_slices, tokens


def countries(n):
    return [["Rank", "Country", "Gold", "Silver", "Bronze"]] + [[str(i), f"Country{i} (C{i})", "1", "2", "3"] for i in range(1, n)]


def test_a_long_table_is_cut_into_small_parts_with_column_names():
    parts = make_slices([Block("table", "Medal table", rows=countries(200))], "Games")
    assert len(parts) > 2 and all(p.tokens < 460 and "| Rank | Country |" in p.content for p in parts)


def test_a_statement_that_fits_stays_whole():
    parts = make_slices([Block("table", "Balance sheet", rows=countries(75))], "Report")
    assert len(parts) == 1 and 450 < tokens(parts[0].content) <= 920


def test_excerpt_shows_the_row_asked_about():
    text = make_slices([Block("table", "Medal table", rows=countries(75))], "Games")[0].content
    seen = excerpt(text, {"country70", "bronze"}, 600)
    assert "Country70" in seen and "| Rank | Country |" in seen and len(seen) <= 600


def test_current_assets_is_not_a_question_about_the_current_edition():
    assert not INDIRECT.search("Acme FY2020 balance sheet total current assets") and INDIRECT.search("current edition of the code")


def test_a_table_asked_for_by_name_is_found_without_a_model():
    from engine.rank import named_tables
    t = [(0, "Note 5 > Taxes", "Note 5\n\n| Deferred taxes | 5 |"),
         (1, "Consolidated Balance Sheet, Acme", "x\n\n| Inventory | 1 |\n| Deferred taxes | 6 |"),
         (2, "Consolidated Income Statement, Acme", "x\n\n| Revenue | 9 |")]
    assert named_tables("Acme 2023 Consolidated Balance Sheets deferred taxes", t) == [1]
    assert named_tables("how do I grow tomatoes in winter", t) == []


def test_two_parts_of_one_table_when_each_holds_a_row():
    from engine.rank import named_tables
    t = [(3, "2004 Games medal table", "x\n\n| 5 | Japan (JPN) |"), (4, "2004 Games medal table", "x\n\n| 20 | Spain (ESP) |"), (5, "2004 Games medal table", "x\n\n| 60 | Peru (PER) |")]
    assert named_tables("2004 Games medal table Japan Spain", t) == [3, 4]


def test_the_table_named_in_the_question_beats_the_page_s_info_box():
    from engine.rank import named_tables
    t = [(0, "2018 World Cup", "x\n\n| Champions | Croatia goals for |"), (7, "Statistics > Final standings", "x\n\n| 2 | Croatia | 14 | 9 |")]
    assert named_tables("2018 World Cup final standings table Croatia goals for", t, "2018 World Cup") == [7]


def test_styling_inside_a_cell_is_not_text():
    from engine.clean import clean_html
    b = clean_html("<html><body><table><tr><th>Team</th><th>GA</th></tr><tr><td><style>.x{margin:0}</style>Morocco</td><td>5</td></tr></table></body></html>").blocks
    assert "margin" not in str([x.rows for x in b]) and "Morocco" in str([x.rows for x in b])


def test_a_table_that_only_mentions_the_statement_is_not_the_statement():
    from engine.rank import named_tables
    t = [(1, "Fair Value of Derivative Instruments in the Consolidated Balance Sheets", "x\n\n| Assets | Liabilities |\n| Total derivatives | 5 |"),
         (2, "Consolidated Statements of Income, Consolidated Balance Sheets", "x\n\n| Cash | 1 |\n| Total current assets | 50 |")]
    assert named_tables("Acme FY2022 Consolidated Balance Sheets Total current assets", t) == [2]


def test_an_untitled_statement_is_recognised_by_its_lines():
    rows = [["", "2023", "2022"], ["Cash", "1", "2"], ["Total assets", "5", "6"], ["Total liabilities", "3", "4"]]
    assert "Balance sheets" in make_slices([Block("table", "Table", rows=rows)], "10-K")[0].title


def test_words_about_the_shape_of_the_answer_do_not_count_as_missing_rows():
    from engine.rank import named_tables
    t = [(7, "2000 Games medal table > Medal table > 2000 Games medal table", "x\n\n| Rank | NOC | Total |\n| --- | --- | --- |\n| 21 | Ukraine | 23 |")]
    assert named_tables("2000 Sydney Games overall medal table Ukraine total medals country row", t, "2000 Games medal table") == [7]


def test_mirrors_and_translations_lead_to_the_real_page():
    from engine.search import english_edition, original_address
    real = "https://en.wikipedia.org/wiki/Brooklyn_Bridge"
    assert original_address("https://en.wikipedia.org/w/index.php?title=Brooklyn_Bridge&oldid=12") == real
    assert original_address("https://en.wikipedia-on-ipfs.org/wiki/Brooklyn_Bridge") == real
    assert original_address("https://example.org/wiki/X") == "https://example.org/wiki/X"
    assert english_edition("https://docs.example.org/zh-hans/5.2/notes/") == "https://docs.example.org/en/5.2/notes/"
    assert english_edition("https://example.org/it-support") is None and english_edition("https://example.org/en/a") is None


def test_the_year_asked_for_beats_a_restated_table_of_another_year():
    from engine.rank import named_tables
    row = "| Property, plant and equipment, net | 1 |\n| Total assets | 2 |"
    t = [(1, "Consolidated Statement of Financial Position, Balance sheets", f"x\n\n| | December 31, 2017 | As restated |\n{row}"),
         (2, "Consolidated Statements of Financial Position", f"x\n\n| December 31, | 2018 | 2017 |\n{row}")]
    assert named_tables("Acme FY2018 Consolidated Statements of Financial Position property plant and equipment net December 31 2018", t)[0] == 2


def test_the_ranking_asked_for_beats_another_ranking_on_the_page():
    from engine.rank import named_tables
    head = "x\n\n| Rank | Name | Population |\n| --- | --- | --- |\n"
    t = [(1, "2010 census > City rankings", head + "| 18 | Detroit, Michigan state | 713,777 |"), (2, "2010 census > State rankings", head + "| 8 | Michigan | 9,883,640 |")]
    assert named_tables("2010 census state rankings Michigan population", t, "2010 census")[0] == 2


def test_test_sets_are_recognised_and_ordinary_help_pages_are_not():
    from engine.service import is_answer_key
    assert is_answer_key('{"question": "a", "answer": "b"}\n' * 3) and is_answer_key("Q1. Expected answer: 5. " * 3)
    assert not is_answer_key("Frequently asked questions. Question: how long? Answer: two days. " * 5)


def test_a_footnote_that_mentions_the_statement_is_not_the_statement():
    from engine.rank import named_tables
    t = [(1, "Allowance for doubtful accounts included in our consolidated balance sheets", "x\n\n| June 30, | 2021 | 2020 |\n| --- | --- | --- |\n| Total | 798 | 816 |"),
         (2, "Item 8, BALANCE SHEETS", "x\n\n| June 30, | 2021 | 2020 |\n| --- | --- | --- |\n| Cash | 1 | 2 |\n| Total assets | 5 | 6 |"),
         (3, "11. Other Current Assets", "x\n\n| (millions) | 2021 | 2020 |\n| --- | --- | --- |\n| Inventory deposits | 1 | 2 |\n| Total | 3 | 4 |")]
    assert named_tables("Acme FY2021 Form 10-K consolidated balance sheets total assets June 30, 2021", t)[0] == 2
    t[1] = (2, "Consolidated Statements of Financial Position", "x\n\n| | 2021 | 2020 |\n| --- | --- | --- |\n| Inventory | 1 | 2 |\n| Total current assets | 5 | 6 |")
    assert named_tables("Acme FY2021 Form 10-K inventory and total current assets January 29, 2022", t)[0] == 2


def test_a_table_of_contents_is_not_the_statement():
    from engine.rank import named_tables
    t = [(1, "For the Fiscal Year Ended January 31, 2020", "x\n\n|  | Page |  |\n| --- | --- | --- |\n| Consolidated Balance Sheet | 52 | 2020 |\n| Inventories | 60 |  |"),
         (2, "Consolidated Balance Sheets", "x\n\n| (millions) | 2020 | 2019 |\n| --- | --- | --- |\n| Inventories | 44 | 45 |\n| Total assets | 5 | 6 |")]
    assert named_tables("Acme Form 10-K fiscal year ended January 31, 2020 consolidated balance sheet inventories", t)[0] == 2
