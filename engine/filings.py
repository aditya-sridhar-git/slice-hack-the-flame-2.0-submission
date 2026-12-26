"""Company filings: name a filing from its cover page, and look up the exact 10-K or 10-Q in the SEC's public index."""
from __future__ import annotations

import json
import re
import time

from .search import Hit
from .trust import written_date

FORM = re.compile(r"\b(?:form\s+)?(10-K|10-Q|20-F|8-K)\b", re.I)
_DATE = r"([A-Z][a-z]+\s+\d{1,2},?\s+\d{4})"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
ANNUAL = re.compile(r"\bannual report\b|\b(?:consolidated )?balance sheets?\b|\b(?:income|cash flow) statements?\b|\bconsolidated statements?\b", re.I)
EXHIBIT = re.compile(r"<tr[^>]*>(?:(?!</tr>).)*?href=\"([^\"]+\.html?)\"(?:(?!</tr>).)*?<td[^>]*>\s*EX-13[^<]*</td>", re.I | re.S)
SUFFIX = {"inc", "corp", "corporation", "co", "company", "companies", "ltd", "plc", "llc", "the", "group", "holdings", "wholesale", "new", "de", "com"}


def filing_title(text: str) -> str | None:
    """For example "Boeing Company, Form 10-K, period ended December 31, 2018", read from the cover page."""
    head = re.sub(r"\s+", " ", text[:9000])
    if not re.search(r"securities and exchange commission", head[:3000], re.I):
        return None
    form = re.search(r"\bform\s+(10-K|10-Q|20-F|8-K)\b", head, re.I)
    period = re.search(rf"(?:fiscal year|quarterly period|quarter|year|period) ended:?\s+{_DATE}", head, re.I)
    if not form or not period:
        return None
    name = re.search(r"([A-Z][\w&.,'’ -]{2,70}?)\s*\(?\s*exact name of registrant", head, re.I)
    who = name[1] if name else ""
    who = re.split(r"\b(?:number:?|file no\.?)\s*[\d-]+\s*|\d{3,}", who, flags=re.I)[-1].strip(" ,-")
    return f"{who + ', ' if who else ''}Form {form[1].upper()}, period ended {period[1]}"


def _words(name: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", name.lower().replace("'", "")) if w not in SUFFIX]


class Filings:
    def __init__(self, fetcher):
        self.fetcher = fetcher
        self.companies: list[tuple[list[str], int]] = []
        self.tickers: dict[str, int] = {}

    async def _json(self, url: str, seconds: float):
        page = await self.fetcher.get(url, seconds)
        return json.loads(page.text) if page.status == 200 else None

    async def prepare(self) -> None:
        """Load the company list before the first question, so a lookup is one small request."""
        data = await self._json(TICKERS, 15)
        self.companies = [(_words(c["title"]), c["cik_str"]) for c in (data or {}).values()]
        self.tickers = {c["ticker"].upper(): c["cik_str"] for c in reversed(list((data or {}).values())) if len(c.get("ticker", "")) >= 3}

    async def find(self, query: str, seconds: float) -> list[Hit]:
        """The filing a question names: company, form and fiscal year or period end date."""
        form = FORM.search(query)
        # "Annual report" and "balance sheets" mean a 10-K too, if the question also gives a year.
        kind = form[1].upper() if form else "10-K" if ANNUAL.search(query) and re.search(r"\b(?:FY\s*)?(?:19|20)\d\d\b", query, re.I) else ""
        if not kind or seconds < 1:
            return []
        end = time.monotonic() + seconds
        if not self.companies:
            await self.prepare()
        plain = query.lower().replace("\u2019", "'")
        # "Lowe's" is a name, "Microsoft's" is not: try both readings.
        readings = [re.findall(r"[a-z0-9]+", t) for t in (plain.replace("'", ""), re.sub(r"'s?\b", "", plain))]
        spans = lambda ws: ws and any(asked[i:i + len(ws)] == ws for asked in readings for i in range(len(asked)))
        # The list is ordered by company size, so the first of the longest names is the likeliest one.
        asked_words = {w for r in readings for w in r}
        match = max((c for c in self.companies if c[0] and c[0][0] in asked_words and spans(c[0])), key=lambda c: len(c[0]), default=None)
        if not match or not form and len(match[0]) == 1 and not re.search(rf"\b{match[0][0].capitalize()}", query):  # A word such as "target" is not a company here.
            match = None
        named = next((t for t in re.findall(r"\b[A-Z]{3,5}\b", query) if t in self.tickers and t not in {"FORM", "USD", "SEC", "GAAP", "INC", "ALL", "NET", "CASH"}), None)
        if named and (not match or len(match[0]) == 1 and match[0][0].upper() != named):  # IBM is listed under its full name.
            match = match or ([named.lower()], self.tickers[named])
        if not match and (first := re.match(r"\W*([A-Z][a-z]{3,})(?:'s|\u2019s)?\b", query)):
            # "Cisco" is listed as "Cisco Systems". Only for a first word that hardly any other company shares.
            alike = [c for c in self.companies if c[0] and c[0][0] == first[1].lower()]
            if 1 <= len({c[1] for c in alike}) <= 3:
                match = alike[0]
        if not match:
            return []
        dates = {d for m in re.finditer(r"[A-Z][a-z]+ \d{1,2},? \d{4}", query) if (d := written_date(m[0]))}
        years = {int(y) + (2000 if len(y) == 2 else 0) for y in re.findall(r"\b(?:FY|fiscal(?: year)?)\s*'?(\d{4}|\d{2})\b", query, re.I)} or {int(y) for y in re.findall(r"\b((?:19|20)\d\d)\b", query)}
        base = f"https://data.sec.gov/submissions/CIK{match[1]:010d}"
        data = await self._json(base + ".json", max(1, end - time.monotonic()))
        if not data:
            return []
        lists = [data["filings"]["recent"]]
        rows = self._rows(lists[0], kind)
        wanted = lambda r: r["end"] in dates or int(r["end"][:4] or 0) in years
        if (dates or years) and not any(map(wanted, rows)):
            for f in data["filings"].get("files", [])[:3]:
                if end - time.monotonic() > 1 and any(f["filingFrom"][:4] <= str(y + 1) and f["filingTo"][:4] >= str(y) for y in years | {int(d[:4]) for d in dates}):
                    rows += self._rows(await self._json("https://data.sec.gov/submissions/" + f["name"], end - time.monotonic()) or {}, kind)
        if dates or years:
            # The newest date in the question is the period end; earlier ones are usually the comparison column.
            rows = sorted(filter(wanted, rows), key=lambda r: (r["end"] == max(dates, default=""), r["end"] in dates, r["end"]), reverse=True)
        name, folder = data.get("name", ""), lambda r: f"https://www.sec.gov/Archives/edgar/data/{match[1]}/{r['id'].replace('-', '')}/"
        hits = [Hit(folder(r) + r["doc"], f"{name}, Form {kind}, period ended {r['end']}", f"The company's own Form {kind} for the period ended {r['end']}, from the SEC filing index.", r["filed"]) for r in rows[:2] if r["doc"]]
        if hits and kind == "10-K" and end - time.monotonic() > 1:
            if own := await self._report(folder(rows[0]) + rows[0]["id"] + "-index.htm", end - time.monotonic()):
                hits.insert(0, Hit(own, f"{name}, annual report to shareholders (Exhibit 13 of Form 10-K), period ended {rows[0]['end']}",
                                   f"The financial statements for the period ended {rows[0]['end']}, filed as Exhibit 13 of the company's Form 10-K.", rows[0]["filed"]))
        return hits[:3]

    async def _report(self, index: str, seconds: float) -> str | None:
        """Some companies file their statements beside the 10-K, as Exhibit 13. The filing's own index says so."""
        try:
            page = await self.fetcher.get(index, seconds)
        except Exception:
            return None
        m = EXHIBIT.search(page.text) if page.status == 200 else None
        return "https://www.sec.gov" + m[1].replace("/ix?doc=", "") if m and m[1].startswith("/") else None

    @staticmethod
    def _rows(f: dict, form: str) -> list[dict]:
        return [{"end": e, "filed": d, "id": a, "doc": p} for t, e, d, a, p in
                zip(f.get("form", []), f.get("reportDate", []), f.get("filingDate", []), f.get("accessionNumber", []), f.get("primaryDocument", [])) if t == form]
