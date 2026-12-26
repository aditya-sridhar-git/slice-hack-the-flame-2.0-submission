"""Which kind of fact a question wants, and whether a passage states it: a birth date, the year something opened, the day a version came out.

Pages often repeat the words of a question without answering it, so this looks for the fact itself."""
from __future__ import annotations

import re

from collections import Counter
from datetime import date

from .rank import states_date_of, versions
from .trust import OFFICIAL, written_date

_YEAR = r"(?<![\d.,])(?:1[0-9]|20)\d\d(?!\d|,\d|\.\d)"
_MONTH = r"(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.?"
_BIRTH = re.compile(rf"\bborn\b[^.\n]{{0,70}}?{_YEAR}|\bborn\b[\s:|*]{{1,6}}[^\n]{{0,60}}?{_YEAR}|\b(?:date|year) of birth\b.{{0,30}}?{_YEAR}"
                    rf"|(?:\(|\b)(?:[^()\n]{{0,80}}?[;,] )?(?:\d{{1,2}} )?(?:{_MONTH} )?(?:\d{{1,2}},? )?{_YEAR}\s?[\u2013\u2014-]\s?(?:\d{{1,2}} )?(?:{_MONTH} )?(?:\d{{1,2}},? )?{_YEAR}\)", re.I)
_ASKS_BIRTH = re.compile(r"\bbirth\s?(?:year|date|day|place)?\b|\bborn\b|\bdate of birth\b", re.I)
_ASKS_WHEN = re.compile(r"\b(?:years?|dates?|when|day)\b", re.I)
_EVENTS = [(re.compile(asked, re.I), found) for asked, found in (
    (r"\b(?:opened|opening|opens|inaugurat\w+)\b", r"\b(?:open(?:ed|ing|s)?|inaugurat\w+)\b"),
    (r"\b(?:found(?:ed|ing|ation)|establish(?:ed|ment))\b", r"\b(?:found(?:ed|ing)|establish(?:ed|ment))\b"),
    (r"\blaunch(?:ed|es)?\b", r"\blaunch(?:ed|es)?\b"),
    (r"\bdedicat(?:ed|ion)\b", r"\bdedicat(?:ed|ion)\b"),
    (r"\b(?:completed|completion)\b", r"\b(?:completed|completion)\b"))]
_RELEASE = re.compile(r"\breleas\w*\b", re.I)
_ASKS_NAME = re.compile(r"\bnamesake\b|\bnamed (?:after|for|in hono)|\borigin of (?:the |its )?name\b", re.I)
_NAMED = re.compile(r"\b(?:re)?named\b[^.\n]{0,80}?\b(?:after|for|in hono(?:u)?r of)\b|\b(?:bears|carries|takes|took|derives|got) (?:his|her|its|their) name\b|\bnamesake\b|\bin honou?r of\b", re.I)
_ASKS_MAKER = re.compile(r"\bwho (?:designed|built|invented|founded)\b|\b(?:original|chief|main|first) (?:designer|architect|engineer|inventor|founder|builder)\b|\bdesigned by whom\b", re.I)
_MADE = re.compile(r"\b(?:designed|built|invented|founded|conceived|engineered)\b[^.\n]{0,60}?\bby\b|\b(?:designer|architect|inventor|founder|chief engineer)s?\b", re.I)
_ASKS_ACCEPTED = re.compile(r"\b(?:papers?|submissions?|articles?) (?:were |was )?accepted\b|\baccepted (?:\w+ )?(?:papers?|submissions?|articles?)\b", re.I)
_ACCEPTED = re.compile(r"\b\d{1,3}(?:,\d{3})+\b|\b\d{3,5}\b", re.I)


class Fact:
    """What one question wants to know. `states` says whether a text gives it."""

    def __init__(self, query: str, version: str | None = None):
        self.kind, self.version, self._event = "", version, None
        if _ASKS_ACCEPTED.search(query):
            self.kind = "count"
        elif _ASKS_BIRTH.search(query):
            self.kind = "birth"
        elif version and _RELEASE.search(query):
            self.kind = "release"
        elif _ASKS_WHEN.search(query) and (event := next((found for asked, found in _EVENTS if asked.search(query)), None)):
            self.kind = "event"
            self._event = re.compile(rf"(?<!after )(?<!before )(?<!since )(?<!until ){event}(?:[^.]|\.(?=\s?\d)){{0,90}}?{_YEAR}|{_YEAR}[^.\n]{{0,120}}?{event}", re.I)
        elif _ASKS_NAME.search(query):
            self.kind = "name"
        elif _ASKS_MAKER.search(query):
            self.kind = "maker"

    def __bool__(self) -> bool:
        return bool(self.kind)

    def states(self, text: str) -> bool:
        if self.kind == "birth":
            return bool(_BIRTH.search(text))
        if self.kind == "count":  # "1,699 papers accepted to the Main Conference"
            return any(_ASKS_ACCEPTED.search(s) and any(not re.fullmatch(r"(?:19|20)\d\d", n) for n in _ACCEPTED.findall(s)) for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", re.sub(r"\s+", " ", text)))
        if self.kind == "release":
            return states_date_of(self.version, text)
        if self.kind in ("name", "maker"):
            return bool((_NAMED if self.kind == "name" else _MADE).search(text))
        return bool(self._event and self._event.search(text))

    def _body(self, s) -> str:
        """A heading such as "After the opening (1933-1982)" is not a statement about the opening."""
        return s.content.removeprefix(s.title) if self.kind == "event" and "\n" in s.content else s.content

    def page_states(self, slices: list) -> bool:
        """A biography gives the birth at its start; further down, a birth is somebody else's."""
        return any(self.states(self._body(s)) for s in (slices[:8] if self.kind == "birth" else slices) if not s.user)

    def passage(self, slices: list, order: list[int]) -> int | None:
        found = [i for i, s in enumerate(slices) if not s.user and self.states(self._body(s))]
        if not found:
            return None
        if self.kind == "birth":  # The page's own subject comes first on it.
            return found[0]
        if self.kind == "count" and (main := [i for i in found if re.search(r"\bmain conference\b", slices[i].content, re.I)]):
            found = main
        place = {i: n for n, i in enumerate(order)}
        return min(found, key=lambda i: (slices[i].kind == "table" and self.kind == "release", place.get(i, len(order)), i))


def birthplace(query: str) -> str:
    """The town in "the London born laureate": London."""
    m = re.search(r"\b([A-Z][\w'\u00c0-\u024f]+(?: [A-Z][\w'\u00c0-\u024f]+)?)[- ]born\b", query)
    # "The Scottish born laureate" gives a nation and not a town.
    return m[1].split()[-1] if m and not re.search(r"(?:ish|ese|ian|ean|ican|man|nch|tch|wiss|reek)$", m[1]) else ""


def born_in(place: str, text: str) -> bool:
    """Whether a biography's first birth statement names the place."""
    m = re.search(r"\bborn\b[\s:|*]*(.{0,170})", text, re.I | re.S)
    return bool(m and re.search(rf"\b{re.escape(place)}\b", m[1], re.I))


def one_version(*texts: str) -> str | None:
    """The version a question turned out to be about, if a text names exactly one."""
    return next((v[0] for t in texts if len(v := versions(t)) == 1), None)


def names_subject(title: str, wanted: str) -> bool:
    """Whether a reference article is about what is wanted: "John A. Roebling - Wikipedia" when Roebling was named, not another engineer."""
    name = re.sub(r"\s*\([^)]*\)", "", re.split(r"\s[|\u2013\u2014-]\s", title)[0])
    words = [w for w in re.findall(r"[^\W\d_]+", name.lower()) if len(w) > 2 and w not in ("the", "and")]
    return bool(words) and words[-1] in re.findall(r"[^\W\d_]+", wanted.lower())


def product_of(query: str) -> str:
    """The name in "previous to newest Acme DB 3.x minor series as of June 2025": Acme DB."""
    m = re.search(r"\b(?:newest|latest|most recent)\s+(.{2,60}?)\s+(?:\d+\.x\b|(?:first|initial|major|minor|stable|feature|release)\b|series\b)", query, re.I)
    if m and not re.fullmatch(r"LTS|long[- ]term support", m[1].strip(), re.I):
        return re.sub(r"\s+(?:LTS|long[- ]term support)$", "", m[1].strip(), flags=re.I)
    m = re.match(r"\s*(.{2,60}?)\s+(?:(?:the\s+)?(?:previous|prior)\s+to\s+)?(?:the\s+)?(?:newest|latest|most recent)\s+(?:LTS|long[- ]term support)\b", query, re.I)  # "Acme DB previous to latest LTS series"
    return m[1].strip() if m else ""


def about_version(version: str, title: str, url: str) -> int:
    """How closely a page is about one version: 0 its own page, 1 a page on many versions, 2 a page on another version or a trial release."""
    base = re.sub(r"(?:\.0)+$", "", version)
    if re.search(r"\b(?:rc|beta|alpha|preview)[\s.-]?\d*\b", f"{title} {url.rsplit('/', 2)[-2:]}", re.I):
        return 2
    named = versions(title)
    if not named and (m := re.search(r"(\d+)[_.-](\d+)(?:[_.-](\d+))?(?:[_-]released?)?(?:\.\w+)?/?$", url)):
        named = [".".join(p for p in m.groups() if p)]
    if not named:
        return 1
    return 0 if any(re.sub(r"(?:\.0)+$", "", n) == base for n in named) else 2


def reputable(host: str) -> bool:
    """Official sites and the standard reference works, as opposed to pages that anybody may have written."""
    return bool(OFFICIAL.search(host) or re.search(r"(?:^|\.)(?:wikipedia\.org|britannica\.com|nobelprize\.org|thecanadianencyclopedia\.ca)$", host))


_ANY_DAY = re.compile(rf"\b(?:19|20)\d\d-\d\d-\d\d\b|\b\d{{1,2}} {_MONTH},? (?:19|20)\d\d\b|\b{_MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? (?:19|20)\d\d\b", re.I)


def _day(text: str) -> str | None:
    return text if re.fullmatch(r"\d{4}-\d\d-\d\d", text) else written_date(text)


def series_asked(query: str, texts: list[str], today: str | None = None) -> str | None:
    """The newest series, or the one before it, on the day that counts, from the release lists themselves.

    "Newest 3.x series as of January 2025" is a matter of comparing dates, which a model sometimes gets wrong. Only answers from a list
    that dates first releases (3.4.0, or 3.4) and has no gap between the two newest series."""
    if not re.search(r"\b(?:newest|latest|most recent)\b", query, re.I) or re.search(r"\bpatch\b", query, re.I) or not re.search(r"\bseries\b|\d\.x\b", query, re.I):
        return None
    limit = today or date.today().isoformat()
    if m := re.search(r"\bas of\b(.{4,30})", query, re.I):
        if not (d := _ANY_DAY.search(m[1])) or not (day := _day(d[0])):
            return None
        limit = day
    major = re.search(r"\b(\d+)\.x\b", query)
    lasting = re.compile(r"\bLTS\b|\blong[- ]term support\b", re.I)  # Only some series get long-term support, and a list marks which.
    lts = bool(lasting.search(query))
    votes: Counter = Counter()
    for text in texts:
        first: dict[tuple[int, int], tuple[bool, str]] = {}  # The line that says "released" counts before one that only mentions the version.
        text = re.sub(r"(?<![\d.])((?:19|20)\d\d)[./](\d\d)[./](\d\d)(?![\d.]*\d)", r"\1-\2-\3", text)  # 2024.08.14 is a day, not a version.
        lines = [x for x in text.split("\n") if x.strip()]
        # "8.3.0" on one line and "Released: 23 Nov 2023" on the next belong together.
        lines = [f"{a} {b}" if len(versions(a)) == 1 and len(a) < 60 and not _ANY_DAY.search(a) and _ANY_DAY.search(b) and not versions(b) else a for a, b in zip(lines, [*lines[1:], ""])]
        for line in lines:
            days, named = _ANY_DAY.findall(line), versions(line)
            if lts:
                if not lasting.search(line):
                    continue
                named = [v for v in named if not any(v != w and v.startswith(w + ".") for w in named)]  # "4.2 LTS | 4.2.30": the series and its latest patch.
            if not days or len(named) != 1 or re.search(r"\d[.-]?(?:rc|beta|alpha|preview)|\b(?:rc|beta|alpha|preview|candidate)\d*\b", line, re.I):
                continue
            part = [int(x) for x in named[0].split(".")]
            if (len(part) == 2 or part[2] == 0) and (not major or part[0] == int(major[1])) and (day := min(filter(None, map(_day, days)), default=None)):  # Beside the release, a row may give the end of support, which is later.
                said, v = bool(re.search(r"\breleased\b", line, re.I)), (part[0], part[1])
                if v not in first or said and not first[v][0]:  # Otherwise the first line stands: later text may date something else.
                    first[v] = (said, day)
        out = sorted(v for v, (_, day) in first.items() if day <= limit)
        days = sorted(date.fromisoformat(first[v][1]) for v in out)
        gaps = sorted((b - a).days for a, b in zip(days, days[1:]))
        if gaps and not lts and (date.fromisoformat(limit) - days[-1]).days > 2.5 * gaps[len(gaps) // 2] + 120:
            continue  # Nothing new for far longer than usual: the list was written long before the day that counts.
        if len(out) >= 2 and (lts or out[-1][0] == out[-2][0] and out[-1][1] == out[-2][1] + 1):
            votes[(out[-2], out[-1])] += 1
    # A list that stops earlier was simply written earlier, so it cannot outvote one that several sources agree goes further.
    known = max((v[1] for v, n in votes.items() if n >= 2), default=None)
    if known:
        votes = Counter({v: n for v, n in votes.items() if v[1] >= known})
    top = votes.most_common(2)
    if not top or len(top) == 2 and top[0][1] == top[1][1]:  # Lists that contradict each other settle nothing.
        return None
    best = top[0][0]
    before = re.search(r"\b(?:previous|prior|before|second)\b", query, re.I)
    return "{}.{}".format(*best[0 if before else 1])


def same_edition(query: str, pages: list[tuple[str, str]]) -> set[int]:
    """Which pages to leave out because they are another version of a page for the version asked for: /docs/9.1/types.html beside /docs/18/types.html."""
    said = set(re.findall(r"(?<![\d.])\d{1,3}(?:\.\d+){0,2}(?![\d.]*\d)", query))
    groups: dict[tuple, list[tuple[int, str]]] = {}
    for i, (url, title) in enumerate(pages):
        host, _, path = re.sub(r"^https?://(?:www\.)?", "", url).partition("/")
        found = re.findall(r"(?<=/)(\d{1,3}(?:\.\d+){0,2}|current|latest|stable|devel|dev)(?=/[^/])", "/" + path)
        if len(found) == 1:
            groups.setdefault((host, ("/" + path).replace(f"/{found[0]}/", "/*/", 1), re.sub(r"[\W\d_]+", " ", title).strip().lower()), []).append((i, found[0]))
    return {i for g in groups.values() if any(v in said for _, v in g) for i, v in g if v not in said}


def pages_for_version(query: str, urls: list[str], limit: int = 2) -> list[str]:
    """The manual page for the version a question names, when a search only found it for other versions: /docs/13/types.html -> /docs/18/types.html."""
    said = set(re.findall(r"(?<=[A-Za-z] )\d{1,3}(?:\.\d+){0,2}(?![\d.]*\d)", query))
    if len(said) != 1:
        return []
    out: list[str] = []
    for u in urls:
        if m := re.search(r"/(?:docs?|documentation|manual|reference)/(?:[a-z]{2}/)?v?(\d{1,3}(?:\.\d+){0,2})(?=/[^/])", u):
            out.append(u[:m.start(1)] + next(iter(said)) + u[m.end(1):])
    return [u for u in dict.fromkeys(out) if u not in urls][:limit]


def own_manual(version: str, url: str) -> str:
    """The notes on a version are kept in every later manual too; its own manual is the one to cite: /en/6.0/releases/4.2/ -> /en/4.2/releases/4.2/."""
    base = re.sub(r"\.0$", "", version)
    m = re.search(rf"(?<=/)(?:\d+\.\d+(?:\.\d+)?|dev|main|master|latest|stable)(?=/(?:[^/?#]+/)*v?{re.escape(base)}(?:\.[a-z]+)?/?$)", url)
    return url[:m.start()] + base + url[m.end():] if m else url


def edition_wanted(query: str, meant: str, there: list[int]) -> int | None:
    """The year of the edition a question is about, among the years there are pages for: the newest, or the one before it.

    `meant` is what the question was worked out to mean; a single year in it settles it."""
    said = set(re.findall(r"(?<!\d)20\d\d(?!\d)", query)) or set(re.findall(r"(?<!\d)20\d\d(?!\d)", meant))
    if len(said) == 1:
        return int(next(iter(said)))
    if said or not re.search(r"\b(?:newest|latest|most recent|last)\b", query, re.I):
        return None
    years = sorted(set(there), reverse=True)
    if re.search(r"\b(?:edition|year|one|conference|meeting)\s+(?:just |right |immediately )?(?:before|prior to|preceding)\b|\b(?:previous|preceding|prior|second)\b", query, re.I):
        return years[0] - 1 if years else None
    return years[0] if years else None


def same_page_of(version: str, urls: list[str], limit: int = 4) -> list[str]:
    """The address of this version's own page, from the address of another version's: /blog/go1.23 -> /blog/go1.24, /3_49_0.html -> /3_50_0.html."""
    part = version.split(".")
    out: list[str] = []
    for u in urls:
        m = re.search(r"(?<![\d._-])(\d{1,2})([._-])(\d{1,2})(?:\2(\d{1,2}))?(?=(?:\.\w+)?/?$|-released/?$)", u)
        if not m or m[1] != part[0] or re.search(r"/(?:19|20)\d\d/", u):  # A dated address has no twin.
            continue
        wanted = m[2].join([*part[:2], *(["0"] if m[4] else [])])
        if (v := u[:m.start()] + wanted + u[m.end():]) not in urls and v not in out:
            out.append(v)
    return out[:limit]
