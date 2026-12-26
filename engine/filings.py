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

    async def _json(self, url: str, seconds: float):
        page = await self.fetcher.get(url, seconds)
        return json.loads(page.text) if page.status == 200 else None

    async def prepare(self) -> None:
        """Load the company list before the first question, so a lookup is one small request."""
        data = await self._json(TICKERS, 15)
        self.companies = [(_words(c["title"]), c["cik_str"]) for c in (data or {}).values()]

    async def find(self, query: str, seconds: float) -> list[Hit]:
        """The filing a question names: company, form and fiscal year or period end date."""
        form = FORM.search(query)
        if not form or seconds < 1:
            return []
        end = time.monotonic() + seconds
        if not self.companies:
            await self.prepare()
        asked = re.findall(r"[a-z0-9]+", query.lower().replace("'", ""))
        spans = lambda ws: ws and any(asked[i:i + len(ws)] == ws for i in range(len(asked)))
        # The list is ordered by company size, so the first of the longest names is the likeliest one.
        match = max((c for c in self.companies if spans(c[0])), key=lambda c: len(c[0]), default=None)
        if not match:
            return []
        dates = {d for m in re.finditer(r"[A-Z][a-z]+ \d{1,2},? \d{4}", query) if (d := written_date(m[0]))}
        years = {int(y) + (2000 if len(y) == 2 else 0) for y in re.findall(r"\b(?:FY|fiscal(?: year)?)\s*'?(\d{4}|\d{2})\b", query, re.I)} or {int(y) for y in re.findall(r"\b((?:19|20)\d\d)\b", query)}
        base = f"https://data.sec.gov/submissions/CIK{match[1]:010d}"
        data = await self._json(base + ".json", max(1, end - time.monotonic()))
        if not data:
            return []
        lists = [data["filings"]["recent"]]
        rows = self._rows(lists[0], form[1].upper())
        wanted = lambda r: r["end"] in dates or int(r["end"][:4] or 0) in years
        if (dates or years) and not any(map(wanted, rows)):
            for f in data["filings"].get("files", [])[:3]:
                if end - time.monotonic() > 1 and any(f["filingFrom"][:4] <= str(y + 1) and f["filingTo"][:4] >= str(y) for y in years | {int(d[:4]) for d in dates}):
                    rows += self._rows(await self._json("https://data.sec.gov/submissions/" + f["name"], end - time.monotonic()) or {}, form[1].upper())
        if dates or years:
            # The newest date in the question is the period end; earlier ones are usually the comparison column.
            rows = sorted(filter(wanted, rows), key=lambda r: (r["end"] == max(dates, default=""), r["end"] in dates, r["end"]), reverse=True)
        return [Hit(f"https://www.sec.gov/Archives/edgar/data/{match[1]}/{r['id'].replace('-', '')}/{r['doc']}",
                    f"{data.get('name', '')}, Form {form[1].upper()}, period ended {r['end']}", f"The company's own Form {form[1].upper()} for the period ended {r['end']}, from the SEC filing index.", r["filed"]) for r in rows[:2] if r["doc"]]

    @staticmethod
    def _rows(f: dict, form: str) -> list[dict]:
        return [{"end": e, "filed": d, "id": a, "doc": p} for t, e, d, a, p in
                zip(f.get("form", []), f.get("reportDate", []), f.get("filingDate", []), f.get("accessionNumber", []), f.get("primaryDocument", [])) if t == form]
