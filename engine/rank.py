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
