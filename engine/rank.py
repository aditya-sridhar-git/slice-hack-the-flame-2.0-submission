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


_CALLED = re.compile(r"\b(\w+)\s+(standings?|rankings?|table|tally|leaderboard)\b", re.I)
_SAME = {"standing", "ranking", "table", "tally", "leaderboard", "classification"}  # Different words for one kind of table.


def subject_tables(query: str, tables: list[tuple[int, str, str]], page: str = "") -> list[int]:
    """The table with a row of figures for each subject of the question: the medal table with a line for Norway in it,
    not a page about Norway, whose tables list only its own sports and years.

    More than one number means parts of one long table. Judged by the rows, since "final standings" may be headed "Tournament ranking"."""
    years = set(re.findall(r"\b(?:19|20)\d\d\b", query))
    called = _CALLED.search(query)
    counted = re.search(r"\b(medals?|goals?|population)\b", query, re.I)
    if not called and not (counted and years):
        return []
    asked = {_stem(w) for w in terms(query)}
    kind = {_stem(w) for w in terms(called[0])} if called else {"medal"} if counted[1].lower().startswith("medal") else {"population"} if counted[1].lower() == "population" else {"standing"}
    names = {_stem(w) for w in terms(" ".join(re.findall(r"\b[A-Z][\w'-]+", query)))}
    fits: dict[str, list[tuple[int, set[str]]]] = {}
    score: dict[str, tuple] = {}
    for i, title, content in tables:
        about = {_stem(w) for w in terms(f"{page} {title}")}
        if years and not years & set(re.findall(r"\b(?:19|20)\d\d\b", f"{page} {title}")):
            continue
        said = (about | _SAME) if about & _SAME else about
        if kind == {"population"}:  # Often named only in the column names.
            said = said | {_stem(w) for w in terms(" ".join(content.split("\n")[:5]))}
        if not kind - {"final", "overall", "full"} <= said:
            continue
        if re.search(r"\bgroups?\b", title, re.I) and "group" not in asked:  # One group's table does not count the later rounds.
            continue
        subjects, held = names - about, set()
        for line in content.split("\n"):
            cells = [c.strip() for c in line.strip("| ").split("|")]
            labels = {_stem(w) for c in cells[:3] for w in terms(c)}
            if len(cells) >= 4 and sum(bool(re.match(r"[+\-\u2212]?\s?\d", c)) for c in cells) >= 3:
                held |= subjects & labels
        if held:
            other = len({w for w in terms(title) if len(w) > 1 and not w.isdigit() and _stem(w) not in asked | _SAME | {_stem(x) for x in terms(page)}})
            fits.setdefault(title, []).append((i, held))
            score[title] = min(score.get(title, (99,)), (not kind <= {_stem(w) for w in terms(title)}, other))
    if not fits:
        return []
    most = max(len(set().union(*(h for _, h in parts))) for parts in fits.values())
    best = min((t for t, parts in fits.items() if len(set().union(*(h for _, h in parts))) == most), key=lambda t: score[t])
    out, seen = [], set()
    for i, held in fits[best]:
        if held - seen:
            out.append(i)
            seen |= held
    return out[:3]


def subject_table(query: str, tables: list[tuple[int, str, str]], page: str = "") -> int | None:
    return next(iter(subject_tables(query, tables, page)), None)


_DAY = rf"(?:\b(?:19|20)\d\d-\d\d-\d\d\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH},?\s+(?:19|20)\d\d\b|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+(?:19|20)\d\d\b)"


def versions(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"(?<![\d.])\d+\.\d+(?:\.\d+)?(?![\d.]*\d)", text)))


def states_date_of(version: str, text: str) -> bool:
    """Whether a text gives the day a version came out: "Go 1.23 is released, 13 August 2024", "3.49.0 | 2025-02-06"."""
    v = rf"(?<![\d.]){re.escape(version)}{'' if version.count('.') > 1 else '(?:[.]0)?'}(?![.]?\d)"
    gap = r"(?:(?!\d+[.]\d+)[^\n])"  # A date behind another number belongs to that one: "1.24 | latest 1.24.11 | 2026-02-03".
    return bool(re.search(rf"(?:{v}{gap}{{0,60}}(?:\n{gap}{{0,60}}){{0,4}}?{_DAY}|{_DAY}[ \t|:\u2013\u2014-]{{1,8}}(?:[A-Za-z]+[ \t]?){{0,2}}{v})", text, re.I))


# These questions need more of the table than the rows they name.
_WHOLE = re.compile(r"\b(?:all|each|every|list|top|most|least|highest|lowest|largest|smallest|biggest|how many (?:countries|nations|teams|states|companies)|compare\w*|rank(?:ed|ing)?|total number)\b", re.I)


def rows_explained(query: str, tables: list[str], page: list[tuple[int, str, str]]) -> int | None:
    """The passage that gives figures for two or more of the rows a question names, beside the table itself.

    A table of types may say "8 bytes, 15 digits" and leave the range to the text below it."""
    said = f" {' '.join(re.findall(r'[a-z0-9]+', query.lower()))} "
    names = {" ".join(re.findall(r"[a-z0-9]+", line.strip("| ").split("|")[0].lower())) for t in tables for line in t.split("\n") if line.startswith("|")}
    asked = [n for n in names if len(n) >= 4 and f" {n} " in said]
    best, most = None, (1, 0)
    for i, kind, text in page:
        if kind == "table" or len(asked) < 2:
            continue
        figures = [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if re.search(r"\d", s)]
        held = [n for n in asked if any(re.search(rf"\b{re.escape(n)}\b", s, re.I) for s in figures)]
        score = (len(held), sum(any(re.search(rf"\b{re.escape(n)}\b", s, re.I) for n in held) for s in figures))
        if len(held) >= 2 and score > most:
            best, most = i, score
    return best


def adds_what_is_missing(query: str, passages: list[tuple[str, str]], first: list[int], ranked: list[int]) -> int | None:
    """A passage with words of the question that none of the chosen ones has, when two chosen ones say much the same: the rule on "cache validation" beside two on proxies."""
    if len(first) < 2 or passages[first[0]][0] != passages[first[1]][0]:
        return None
    has = lambda i: {_stem(w) for w in terms(" ".join(passages[i]))}
    left = {_stem(w) for w in terms(query)} - set().union(*(has(i) for i in first))
    if len(left) < 2:
        return None
    best = max((i for i in ranked[:6] if i not in first), key=lambda i: len(left & has(i)), default=None)
    return best if best is not None and len(left & has(best)) >= 2 else None


_OFFICE = set("local official officer manager coordinator planner director head lead owner chief senior junior assistant staff team member person someone who setting set up running run organising organizing organiser organizer large small big new first buyer specialist expert consultant worker planning".split())


def made_for(role: str, text: str) -> int:
    """How plainly a page speaks to a reader: the words of the role that say what it is about, "disaster relief" and not "coordinator", with more for two that stand together."""
    line = [_stem(w) for w in re.findall(r"[a-z]+", role.lower())]
    words = [w for w in line if w not in _OFFICE and w not in STOP and len(w) > 2]
    body = f" {' '.join(_stem(w) for w in re.findall(r'[a-z]+', text.lower()))} "
    return sum(f" {w} " in body for w in dict.fromkeys(words)) + sum(f" {a} {b} " in body for a, b in zip(line, line[1:]) if a in words and b in words)


_IDENTIFIER = re.compile(r"(?<![\w./-])(?:--?[a-z][\w-]{2,}|[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+|[a-z]+[a-z0-9]*(?:[A-Z][a-z0-9]+)+)(?![\w/])")


def defines(query: str, passages: list[tuple[str, str]]) -> int | None:
    """The passage that defines a setting or name the question gives: an entry that starts with it ("SETTINGS_MAX_FRAME_SIZE (0x05):"), or a section headed by it.

    Other passages only use the name. Given (title, content) of each passage. Nothing when the page has no such entry, or the question names several."""
    names = list(dict.fromkeys(_IDENTIFIER.findall(query)))
    if len(names) != 1:
        return None
    name, best, most = re.escape(names[0]), None, 0
    for i, (title, content) in enumerate(passages):
        body = content.removeprefix(title)
        entry = re.search(rf"(?:^|\n)[ \t>*`\u2022-]*{name}`?[ \t]*(?:\([^)\n]{{1,60}}\)[ \t]*)?(?::|\u2014|\u2013|\n|$)", body)
        score = 2 * bool(entry) + 3 * bool(re.fullmatch(rf"[\d.\s`]*{name}\b.{{0,40}}", title.split(" > ")[-1]))
        if entry and re.search(r"\b(?:default|initial|valid|allowed|maximum|minimum|specif\w+|indicat\w+|controls?|sets?|determines?)\b", body[entry.end():entry.end() + 700], re.I):
            score += 2
        if score > most:
            best, most = i, score
    return best if most >= 3 else None


def rows_asked(query: str, title: str, content: str) -> list[int]:
    """The lines of a table that the question names, by their number below the column names. Empty when that is not clear.

    Every word of the question that the table's row names hold must be covered; otherwise the whole table is the safer answer."""
    if _WHOLE.search(query):
        return []
    lines = content.split("\n")
    top = next((n for n, l in enumerate(lines) if re.match(r"\|(?: --- \|)+", l)), None)
    if top is None:
        return []
    asked = {_stem(w) for w in terms(query)} - {_stem(w) for w in terms(title)} - _FORM - {_stem(w) for w in terms(lines[top - 1])}
    asked = {w for w in asked if not w.isdigit() and not _WHEN.fullmatch(w)}
    cells = [[c.strip() for c in l.strip().strip("|").split("|")] for l in lines[top + 1:]]
    # A year is a column name; "4 bytes" and "15 decimal digits precision" are figures with their unit.
    figure = lambda c: bool(re.search(r"\d", c)) and (not re.search(r"[a-z]{3}", c, re.I) or bool(re.fullmatch(r"[~+\u2212-]?\d[\d,.]*(?: [a-z]+){1,3}", c))) and not re.fullmatch(r"(?:19|20)\d\d", c)
    names, data = [], []
    for row in cells:
        label = next((c for c in row if re.search(r"[a-z]{2}", c, re.I)), "")
        names.append({_stem(w) for w in terms(re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", label))})
        data.append(any(figure(c) for c in row))
    full = [n for n, name in enumerate(names) if data[n] and name & asked and name - {"net", "total"} <= asked and name <= {_stem(w) for w in terms(query)} | {"net"}]
    # "Total assets" is not asked for by "total current assets": a row inside another named row counts only if the question says it by itself.
    said = " ".join(_stem(w) for w in re.findall(r"[a-z0-9]+", query.lower()))
    spoken = lambda n: " ".join(_stem(w) for w in re.findall(r"[a-z0-9]+", re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", next(c for c in cells[n] if re.search(r"[a-z]{2}", c, re.I))).lower()))
    full = [n for n in full if not any(names[n] < names[m] for m in full) or f" {spoken(n)} " in f" {said} "]
    if not full:
        return []
    chosen, there = set(full), asked & set().union(*(names[n] for n in range(len(names)) if data[n]))
    if there - set().union(*(names[n] for n in full)) or len(chosen) > 8:
        return []
    first = next((n for n, name in enumerate(names) if data[n] and name), 0)
    if first <= 4:  # Dates and units often take up the first lines of the table itself.
        chosen |= set(range(first))
    for n in full:  # The heading right above a row says what it belongs to.
        above = next((m for m in range(n - 1, max(-1, n - 25), -1) if names[m] and not data[m]), None)
        if above is not None:
            chosen.add(above)
    return sorted(chosen)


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
