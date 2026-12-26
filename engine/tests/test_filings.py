import json

from engine.clean import clean_html
from engine.filings import Filings, filing_title
from engine.slice import make_slices
from .helpers import page


class Fake:
    def __init__(self, pages): self.pages = pages
    async def get(self, url, seconds=8, account=None, is_wall=None):
        from engine.fetch import Fetched
        return Fetched(url, 200, "application/json", json.dumps(self.pages[url]))


INDEX = {
    "https://www.sec.gov/files/company_tickers.json": {"0": {"cik_str": 7, "title": "ACME TOOLS CO INC"}, "1": {"cik_str": 8, "title": "ACME CORP"}},
    "https://data.sec.gov/submissions/CIK0000000007.json": {"name": "ACME TOOLS CO INC", "filings": {"files": [], "recent": {
        "form": ["10-K", "10-Q", "10-K", "10-K"], "reportDate": ["2020-02-01", "2019-11-02", "2019-02-02", "2018-02-03"],
        "filingDate": ["2020-03-23", "2019-12-01", "2019-03-28", "2018-04-02"], "accessionNumber": ["1-20-1", "1-19-9", "1-19-3", "1-18-2"],
        "primaryDocument": ["a20.htm", "q.htm", "a19.htm", "a18.htm"]}}}}


async def test_the_named_filing_is_found():
    hits = await Filings(Fake(INDEX)).find("Acme Tools FY2019 Form 10-K balance sheet February 2, 2019 February 3, 2018", 5)
    assert hits[0].url == "https://www.sec.gov/Archives/edgar/data/7/1193/a19.htm" and hits[0].date == "2019-03-28"


async def test_other_questions_do_not_use_the_index():
    f = Filings(Fake({}))
    assert await f.find("Acme Tools revenue", 5) == []


def test_filing_is_named_from_its_cover():
    cover = "UNITED STATES SECURITIES AND EXCHANGE COMMISSION Washington FORM 10-K Annual report For the fiscal year ended December 31, 2018 Commission File No. 1-442 THE ACME COMPANY (Exact name of registrant)"
    assert filing_title(cover) == "THE ACME COMPANY, Form 10-K, period ended December 31, 2018"
    assert filing_title("A blog about Form 10-K") is None


def test_statement_table_is_captioned_and_compact():
    cell = lambda *c: "<tr>" + "".join(f"<td{' colspan=2' if x == 'wide' else ''}>{t}</td>" for t, x in c) + "</tr>"
    html = page("<p>" + "Notes are long. " * 200 + "</p><div>Acme and Subsidiaries</div><div>Consolidated Balance Sheets</div><table>"
                + cell(("(in millions)", ""), ("2018", "wide"), ("2017", "wide")) + cell(("Inventories", ""), ("$", ""), ("5,409", ""), ("$", ""), ("5,209", ""))
                + cell(("Loss", ""), ("", ""), ("(12", ""), ("", ""), ("(9", "")) + "</table>")
    table = next(s for s in make_slices(clean_html(html).blocks, "Doc") if s.kind == "table")
    assert "Acme and Subsidiaries, Consolidated Balance Sheets" in table.title
    assert "| Inventories | $ 5,409 | $ 5,209 |" in table.content and "| (in millions) | 2018 | 2017 |" in table.content
