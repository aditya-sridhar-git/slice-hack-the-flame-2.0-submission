"""Court opinions published as PDFs have no title. Read the parties, court and filing date from the first page."""
from __future__ import annotations

import re

ROLE = re.compile(r"^(?:cross-?)?(?:petitioners?|respondents?|plaintiffs?|defendants?|appell(?:ants?|ees?)|movants?)\b", re.I)
COURT = re.compile(r"\b((?:United States )?(?:Supreme Court|Court of Appeals|District Court|Bankruptcy Court|High Court|Court of [A-Z]\w+)(?:\s+(?:of|for)\s+the\s+[A-Z][\w ]{3,45}?(?:Circuit|District of \w+|United States|Columbia))?)", re.I)
ORG = re.compile(r"\b(?:inc|llc|ltd|corp|co|company|bank|union|city|county|state|states|united|department|board|commission|association|university|enterprises|group|et al)\b\.?", re.I)
FILED = re.compile(r"\b(?:filed|decided|date filed|opinion filed)\s*:?\s*([A-Z][a-z]+ \d{1,2}, \d{4}|\d{1,2} [A-Z][a-z]+ \d{4})", re.I)
SMALL = {"Of", "The", "For", "And"}


def _party(lines: list[str]) -> str:
    name = re.sub(r"\s+", " ", " ".join(lines)).split(",")[0].strip(" .;")
    if name.isupper():
        name = name.title()
    # The usual short form of a case uses surnames for people and full names for organisations.
    if not ORG.search(name) and 1 < len(name.split()) <= 4:
        name = name.split()[-1]
    return name


def court_opinion(text: str) -> tuple[str, str] | None:
    """(title, filing date text) when the text opens like a court opinion; otherwise None."""
    head = text[:3000]
    court = COURT.search(re.sub(r"\s+", " ", head))
    if not court:
        return None
    # In a caption the right-hand column follows a line of asterisks or brackets; only the left column names parties.
    lines = [re.split(r"\s*[*)|§]\s*", l, maxsplit=1)[0].strip() for l in head.split("\n")]
    for i, line in enumerate(lines):
        if not re.fullmatch(r"(?:v|vs|versus)\.?", line, re.I):
            continue
        before: list[str] = []
        for l in reversed(lines[max(0, i - 8):i]):
            if re.match(r"_{3,}|-{3,}|nos?\b\.?\s*\d", l, re.I):
                break
            if l and not ROLE.match(l):
                before.insert(0, l)
        after: list[str] = []
        for l in lines[i + 1:i + 7]:
            if ROLE.match(l) or re.match(r"_{3,}|-{3,}", l):
                break
            if l:
                after.append(l)
        one, two = _party(before), _party(after)
        if one and two and len(one) < 80 and len(two) < 80:
            break
    else:
        m = re.search(r"^([A-Z][A-Z0-9 .,&'’-]{2,80}?) v\. ([A-Z][A-Z0-9 .&'’-]{2,60})", head, re.M)
        if not m:
            return None
        one, two = _party([m[1]]), _party([m[2]])
    name = " ".join(w.lower() if w in SMALL else w for w in court[1].title().split())
    filed = FILED.search(re.sub(r"\s+", " ", head))
    return f"{one} v. {two} (court opinion, {name})", filed[1] if filed else ""
