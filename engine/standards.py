"""Standards that a question names by their number, found at their publisher: RFC 2119, PEP 8."""
from __future__ import annotations

import re
from collections import Counter

from .search import Hit

_SERIES = (("RFC", lambda n: f"https://www.rfc-editor.org/rfc/rfc{n}.html"), ("PEP", lambda n: f"https://peps.python.org/pep-{n:04d}/"))


def cited(titles: list[str], urls: list[str]) -> Hit | None:
    """The one standard that several search results are about, when the question described it without its number."""
    votes: Counter = Counter()
    for title, url in zip(titles, urls):
        named = {(name, int(n)) for name, _ in _SERIES for n in re.findall(rf"(?<![a-z]){name}[\s_-]{{0,3}}0*(\d{{1,5}})(?!\d)", f"{title} {url}", re.I)}
        votes.update(named if len(named) == 1 else ())
    top = votes.most_common(2)
    if not top or top[0][1] < 2 or len(top) == 2 and top[1][1] * 2 > top[0][1]:
        return None
    name, n = top[0][0]
    return Hit(dict(_SERIES)[name](n), f"{name} {n}")


class Standards:
    async def find(self, query: str, seconds: float) -> list[Hit]:
        out = []
        for name, address in _SERIES:
            numbers = {int(n) for n in re.findall(rf"\b{name}[\s-]?0*(\d{{1,5}})\b", query, re.I)}
            if len(numbers) == 1:  # With several, no single one is the document asked for.
                n = numbers.pop()
                out.append(Hit(address(n), f"{name} {n}"))
        return out if len(out) == 1 else []
