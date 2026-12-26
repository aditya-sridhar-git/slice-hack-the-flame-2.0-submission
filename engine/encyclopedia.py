"""The encyclopedia's article on the very thing a question names: the tower, when the question is whom the tower is named for."""
from __future__ import annotations

import json
import re
from urllib.parse import quote, urlencode

from .facts import Fact
from .search import Hit

_API = "https://en.wikipedia.org/w/api.php"
_LEAD = re.compile(r"^(?:(?:who|whom|what|which|whose|where|how|did|does|is|was|were|the|a|an|of|for|by|original|chief|name|names|named|namesake|designer|architect|engineer|designed|built|origin|get|got)\s+)+", re.I)


def possible_titles(query: str) -> list[str]:
    """What the article could be called, longest first: the words from the name on. Empty unless the question names a thing and asks who is behind it."""
    if Fact(query).kind not in ("name", "maker"):
        return []
    words = _LEAD.sub("", query.strip()).rstrip("?.! ").split()
    if not words or not re.match(r"[A-Z]", words[0]):
        return []
    least = 2 if len(words) > 1 and re.match(r"[A-Z]", words[1]) else 1  # "Gem" is not what "Gem Tower" means.
    return [" ".join(words[:n]) for n in range(min(8, len(words)), least - 1, -1)]


def people_named(query: str, needs: str, searches: list[str]) -> list[str]:
    """The names in what an indirect question turned out to mean, without those the question already had."""
    found = re.findall(r"\b[A-Z][\w'-]+(?: (?:[A-Z][\w'-]*\.?|de|van|von|der|la|di|da|of))* [A-Z][\w'-]+", "\n".join([needs, *searches]))
    return [n for n in dict.fromkeys(found) if n not in query and not set(n.split()) <= set(re.findall(r"[\w'-]+", query))][:6]


class Encyclopedia:
    def __init__(self, fetcher):
        self.fetcher = fetcher

    async def find(self, query: str, seconds: float) -> Hit | None:
        return await self.first_of(possible_titles(query), seconds)

    async def first_of(self, wanted: list[str], seconds: float) -> Hit | None:
        """The first of these names that has an article, under the article's own name."""
        if not wanted:
            return None
        page = await self.fetcher.get(f"{_API}?{urlencode({'action': 'query', 'titles': '|'.join(wanted), 'redirects': 1, 'prop': 'pageprops', 'ppprop': 'disambiguation', 'format': 'json', 'formatversion': 2})}", seconds)
        if page.status != 200:
            return None
        found = json.loads(page.text).get("query", {})
        there = {p["title"] for p in found.get("pages", []) if not p.get("missing") and not p.get("invalid") and "disambiguation" not in p.get("pageprops", {})}
        for name in wanted:
            for step in ("normalized", "redirects"):
                name = next((m["to"] for m in found.get(step, []) if m["from"] == name), name)
            if name in there:
                return Hit(f"https://en.wikipedia.org/wiki/{quote(name.replace(' ', '_'), safe=chr(39) + '/:(),_-.!*')}", name)
        return None
