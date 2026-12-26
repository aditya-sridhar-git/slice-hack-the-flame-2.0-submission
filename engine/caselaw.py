"""Look up a US court opinion by its citation in Harvard Law School Library's open copy of the published reporters."""
from __future__ import annotations

import json
import re

from .search import Hit

REPORTERS = {"U.S.": "us", "F.": "f", "F.2d": "f2d", "F.3d": "f3d", "F. Supp.": "f-supp", "F. Supp. 2d": "f-supp-2d", "F. Supp. 3d": "f-supp-3d"}
_BY_KEY = {re.sub(r"[\s.]", "", k).lower(): v for k, v in REPORTERS.items()}
CITE = re.compile(r"\b(\d{1,4})\s+(U\.\s?S\.|F\.\s?Supp\.(?:\s?[23]d)?|F\.\s?[23]d|F\.)\s+(\d{1,4})\b")


class CaseLaw:
    def __init__(self, fetcher):
        self.fetcher = fetcher

    async def find(self, query: str, seconds: float) -> list[Hit]:
        m = CITE.search(query)
        if not m or seconds < 1:
            return []
        slug = _BY_KEY[re.sub(r"[\s.]", "", m[2]).lower()]
        base, name = f"https://static.case.law/{slug}/{m[1]}", f"{int(m[3]):04d}-01"
        page = await self.fetcher.get(f"{base}/cases/{name}.json", seconds)
        if page.status != 200:
            return []
        case = json.loads(page.text)
        day = str(case.get("decision_date", ""))
        court = (case.get("court") or {}).get("name_abbreviation", "")
        title = f"{case.get('name_abbreviation', '')}, {m[1]} {m[2]} {m[3]} ({court} {day[:4]})"
        return [Hit(f"{base}/html/{name}.html", title, f"{title}. Full text of the opinion as published in the reporter.", day if len(day) == 10 else None)]
