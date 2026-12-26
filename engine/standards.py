"""Standards that a question names by their number, found at their publisher: RFC 2119, PEP 8."""
from __future__ import annotations

import re

from .search import Hit

_SERIES = (("RFC", lambda n: f"https://www.rfc-editor.org/rfc/rfc{n}.html"), ("PEP", lambda n: f"https://peps.python.org/pep-{n:04d}/"))


class Standards:
    async def find(self, query: str, seconds: float) -> list[Hit]:
        out = []
        for name, address in _SERIES:
            numbers = {int(n) for n in re.findall(rf"\b{name}[\s-]?0*(\d{{1,5}})\b", query, re.I)}
            if len(numbers) == 1:  # With several, no single one is the document asked for.
                n = numbers.pop()
                out.append(Hit(address(n), f"{name} {n}"))
        return out if len(out) == 1 else []
