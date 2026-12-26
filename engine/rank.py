"""Rank slices by keyword (FTS5) and by meaning (sqlite-vec), then merge the two lists.

The index lives in memory for one request, so other questions and signed-in pages cannot leak in."""
from __future__ import annotations

import re
import sqlite3
import struct

import sqlite_vec

STOP = set("a an and are as at be been by can did do does for from had has have how i if in is it its me my no not of on or our should so than that the their them then there these they this those to was we were what when where which who why will with would you your".split())


def terms(text: str) -> list[str]:
    return list(dict.fromkeys(w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and (len(w) > 1 or w.isdigit())))


def _db() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    return db


def keyword_rank(query: str, texts: list[str], titles: list[str] | None = None) -> list[int]:
    words = terms(query)
    if not words or not texts:
        return []
    db = _db()
    try:
        db.execute("create virtual table k using fts5(title, body, tokenize='porter unicode61')")
        db.executemany("insert into k(rowid, title, body) values (?,?,?)", [(i, (titles or [""] * len(texts))[i], t) for i, t in enumerate(texts)])
        # Words that stand together in the question count again when they stand together on the page: "main conference", "total assets".
        line = [w for w in re.findall(r"[a-z0-9]+", query.lower())]
        pairs = list(dict.fromkeys(f"{a} {b}" for a, b in zip(line, line[1:]) if a in words and b in words))
        match = " OR ".join(f'"{w}"' for w in [*words[:40], *pairs[:30]])
        return [r[0] for r in db.execute("select rowid from k where k match ? order by bm25(k, 2.0, 1.0)", (match,))]
    finally:
        db.close()


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


# Words about the shape of the answer, which no table repeats.
_FORM = {"country", "countri", "row", "column", "table", "overall", "figure", "amount", "number", "count", "all", "list", "value", "absolute", "official"}


_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_STATEMENT = re.compile(r"\bbalance sheets?\b|\bfinancial (?:position|condition)\b|\bstatements? of (?:income|operations|earnings|cash flows?)\b|\bincome statements?\b", re.I)
_WHEN = re.compile(rf"fiscal|years?|ended|period|quarter|{_MONTH}")  # "Fiscal year ended January 31" is a date, not the name of a table.
_REPORT = re.compile(r"\b10-?[KQ]\b|\b20-?F\b|\bannual report\b|\bbalance sheets?\b|\bfinancial (?:statements?|position)\b", re.I)


def _longest_row(phrases: list[list[str]], content: str) -> int:
    """How many words in a row of the question one line of the table is labelled with: 3 for "Total current assets"."""
    best = 0
    for l in content.split("\n\n", 1)[-1].split("\n"):
        label = [_stem(w) for w in re.findall(r"[a-z0-9]+", next((c for c in l.strip("| ").split("|") if re.search(r"[a-z]", c, re.I)), "").lower())]
        for ph in phrases:
            for n in range(len(ph), best, -1):
                if any(label[b:b + n] == ph[a:a + n] for a in range(len(ph) - n + 1) for b in range(len(label) - n + 1)):
                    best = n
                    break
    return best


def named_tables(query: str, tables: list[tuple[int, str, str]], page: str = "") -> list[int]:
    """Tables the question asks for by name ("Consolidated Balance Sheet", "medal table") that hold the rows it asks about.

    Given (number, title, content). At most two, the second only for rows the first lacks. Empty when nothing fits clearly."""
    line = [_stem(w) for w in terms(query)]
    years = set(re.findall(r"(?:19|20)\d\d\b", query))
    asked, best, common = set(line), [], {_stem(w) for w in terms(page)}
    # The question in pieces, cut at numbers and months, so that a date in a heading is not taken for a row,
    # and without the statement's name, which is a row only in a table of contents.
    phrases = [p for p in ([_stem(w) for w in re.findall(r"[a-z]+", part)] for part in re.split(rf"[^a-z\s]+|\b{_MONTH}(?![a-z])", _STATEMENT.sub(" 0 ", query).lower())) if p]
    report = bool(_REPORT.search(query))
    for i, title, content in tables:
        name = [_stem(w) for w in terms(title)]
        run = max((n for n in range(1, len(line) + 1) for a in range(len(line) - n + 1) if any(name[b:b + n] == line[a:a + n] for b in range(len(name) - n + 1))), default=0)
        rows = {w for w in asked - set(name) - _FORM if not w.isdigit()}
        held = rows & {_stem(w) for w in terms(content.split("\n\n", 1)[-1])}
        # "Final standings" says more than the page's own name, which every table on the page carries.
        special = len({w for w in name if w in asked and w not in common and not w.isdigit() and not _WHEN.fullmatch(w)})
        if not special and "| --- | --- | --- |" not in content:  # A page's two-column info box is named after the page, not after the question.
            continue
        statement = report and bool(_STATEMENT.search(title))
        row = _longest_row(phrases, content) if statement or run >= 2 or special >= 2 else 0
        if run >= 2 or special >= 2 or statement and row >= 2:
            # Rows named in full ("total current assets") count most, then a title without other subjects in it:
            # "Fair value of derivatives in the balance sheet" is not the balance sheet.
            body = " ".join(_stem(w) for w in re.findall(r"[a-z0-9]+", content.split("\n\n", 1)[-1].lower()))
            pairs = sum(f" {a} {b} " in f" {body} " for a, b in zip(line, line[1:]) if {a, b} & rows)
            other = len({w for w in name if w not in asked and w not in common})
            # A restated table for another year has the same name and rows, so the year asked for comes first.
            dated = len(years & set(re.findall(r"\b(?:19|20)\d\d\b", title + " " + content)))
            # "Allowance included in our consolidated balance sheets" shares three words with the question, but is mostly about something else.
            fit = special * special / (special + other) if special else 0
            best.append(((dated, round(fit + row + statement, 2), pairs, len(held), -other, run), len(held), -i, held, rows, special >= 2 or statement and row >= 2))
    if not best:
        return []
    best.sort(key=lambda b: b[:3], reverse=True)
    # A table with the right name but not the rows, such as a fact box, gives way to one for the same year that has them.
    best = [b for b in best if b[0][0] == best[0][0][0] and b[1] and (b[1] >= 0.4 * len(b[4]) or b[5])]
    if not best:
        return []
    _, _, i, held, *_ = best[0]
    more = max((b for b in best[1:] if tables_title(tables, -b[2]) == tables_title(tables, -i)), key=lambda b: len(b[3] - held), default=None)
    return [-i] + ([-more[2]] if more and more[3] - held else [])


_CALLED = re.compile(r"\b(\w+)\s+(standings|rankings?|table|tally|leaderboard)\b", re.I)
# "population by province and territory", but not "designed by" or "by the".
_BY = re.compile(r"\b(?!\w+(?:ed|en|wn)\b)([a-z]\w{2,})\s+by\s+(?!the\b|an?\b)([a-z]\w+)(?:\s+(?:and|or)\s+[a-z]\w+)?\b")


def called_table(query: str) -> re.Match | None:
    """The words with which a question names a table that lists many subjects."""
    return _CALLED.search(query) or _BY.search(query)


def whole_table(query: str) -> str:
    """The question without the one row it asks about: a search with "Norway" in it finds pages on Norway, not the table of all countries."""
    if not (m := called_table(query)):
        return query
    start = query[:m.end()].strip()
    years = set(re.findall(r"\b(?:19|20)\d\d\b", query))
    return start if len(terms(start)) >= 4 and years & set(re.findall(r"\b(?:19|20)\d\d\b", start)) else query


def flat_table(query: str, sections: list[tuple[int, str, str]], page: str = "") -> int | None:
    """The same as subject_table for a table that reached us as plain lines: "6 Norway 1,098 1,033 +65"."""
    if not (m := called_table(query)):
        return None
    years = set(re.findall(r"\b(?:19|20)\d\d\b", query))
    kind = {_stem(w) for w in terms(m[0])}
    names = {_stem(w) for w in terms(" ".join(re.findall(r"\b[A-Z][\w'-]+", query)))}
    for i, title, content in sections:
        lines = content.split("\n")
        rows = [n for n, l in enumerate(lines) if re.match(r"\W*(?:\d{1,3}\s+)?[A-Z][^\d|]{2,40}(?:\s[+\-\u2212]?\d[\d,.]*%?){3,}\s*$", l)]
        if len(rows) < 4:
            continue
        about = f"{page} {title} {' '.join(lines[max(0, rows[0] - 6):rows[0]])}"
        if years and not years & set(re.findall(r"\b(?:19|20)\d\d\b", about)) or not kind <= {_stem(w) for w in terms(about)}:
            continue
        subjects = names - {_stem(w) for w in terms(f"{page} {title}")}
        if any(subjects & {_stem(w) for w in terms(lines[n])} for n in rows):
            return i
    return None


def subject_rows(query: str, title: str, content: str, page: str = "") -> list[int]:
    """Line numbers of the rows about the subjects of the question: Japan and Spain in a medal table of eighty countries."""
    names = {_stem(w) for w in terms(" ".join(re.findall(r"\b[A-Z][\w'-]+", query)))} - {_stem(w) for w in terms(f"{page} {title}")}
    rows = []
    for n, line in enumerate(content.split("\n")):
        cells = [c.strip() for c in line.strip("| ").split("|")]
        if len(cells) >= 4 and names & {_stem(w) for c in cells[:3] for w in terms(c)} and sum(bool(re.match(r"[+\-\u2212]?\d", c)) for c in cells) >= 3:
            rows.append(n)
    return rows


def subject_table(query: str, tables: list[tuple[int, str, str]], page: str = "") -> int | None:
    """The table named in the question that has a row for its subject: the medal table with a line for Norway in it,
    not a page about Norway, whose tables list only its own sports and years."""
    years = set(re.findall(r"\b(?:19|20)\d\d\b", query))
    called = called_table(query)
    if not called:
        return None
    kind = {_stem(w) for w in terms(called[0])}  # "final standings" is not met by a group's standings
    names = {_stem(w) for w in terms(" ".join(re.findall(r"\b[A-Z][\w'-]+", query)))}
    for i in named_tables(query, tables, page):
        _, title, content = next(t for t in tables if t[0] == i)
        about = f"{page} {title}"
        if years and not years & set(re.findall(r"\b(?:19|20)\d\d\b", about)):
            continue
        if not kind <= {_stem(w) for w in terms(about)}:
            continue
        subjects = names - {_stem(w) for w in terms(about)}
        for line in content.split("\n"):
            cells = [c.strip() for c in line.strip("| ").split("|")]
            labels = {_stem(w) for c in cells[:3] for w in terms(c)}
            if len(cells) >= 4 and subjects & labels and sum(bool(re.match(r"[+\-\u2212]?\d", c)) for c in cells) >= 3:
                return i
    return None


_DAY = rf"(?:\b(?:19|20)\d\d-\d\d-\d\d\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH},?\s+(?:19|20)\d\d\b|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+(?:19|20)\d\d\b)"


def versions(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"(?<![\d.])\d+\.\d+(?:\.\d+)?(?![\d.]*\d)", text)))


def states_date_of(version: str, text: str) -> bool:
    """Whether a text gives the day a version came out: "Go 1.23 is released, 13 August 2024", "3.49.0 | 2025-02-06"."""
    v = rf"(?<![\d.]){re.escape(version)}{'' if version.count('.') > 1 else '(?:[.]0)?'}(?![.]?\d)"
    gap = r"(?:(?!\d+[.]\d+)[^\n])"  # A date behind another number belongs to that one: "1.24 | latest 1.24.11 | 2026-02-03".
    return bool(re.search(rf"(?:{v}{gap}{{0,60}}(?:\n{gap}{{0,60}}){{0,4}}?{_DAY}|{_DAY}[ \t|:\u2013\u2014-]{{1,8}}(?:[A-Za-z]+[ \t]?){{0,2}}{v})", text, re.I))


def tables_title(tables: list[tuple[int, str, str]], number: int) -> str:
    return next(t for i, t, _ in tables if i == number)


def vector_rank(query: list[float], vectors: dict[int, list[float]]) -> list[int]:
    if not vectors:
        return []
    pack = lambda v: struct.pack(f"{len(v)}f", *v)
    db = _db()
    try:
        db.execute(f"create virtual table v using vec0(embedding float[{len(query)}] distance_metric=cosine)")
        db.executemany("insert into v(rowid, embedding) values (?,?)", [(i, pack(v)) for i, v in vectors.items()])
        return [r[0] for r in db.execute("select rowid from v where embedding match ? and k = ? order by distance", (pack(query), min(len(vectors), 4000)))]
    finally:
        db.close()


def merge(*rankings: list[int], k: int = 20) -> dict[int, float]:
    """Reciprocal rank fusion."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for place, i in enumerate(ranking):
            scores[i] = scores.get(i, 0) + 1 / (k + place)
    return scores
