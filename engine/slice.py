"""Cut clean blocks into small, addressable slices."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .clean import Block, split_sentences
from .contracts import clip

TARGET = 300  # tokens in a text slice
WHOLE_PAGE = 450  # a page this small is already the right piece
TABLE_MAX = 900


def tokens(text: str) -> int:
    return (len(text) + 3) // 4


@dataclass
class Slice:
    slice_id: str
    kind: str
    title: str
    content: str
    tokens: int
    user: bool = False


def _rows(rows: list[list[str]]) -> tuple[str, list[str]]:
    width = max(map(len, rows))
    lines = ["| " + " | ".join(r + [""] * (width - len(r))) + " |" for r in rows]
    return lines[0] + "\n|" + " --- |" * width, lines[1:]


def _pieces(text: str) -> list[str]:
    """Split one long block at line or sentence ends, never inside a sentence."""
    if tokens(text) <= TARGET:
        return [text]
    out, cur = [], ""
    for line in text.split("\n"):
        for i, s in enumerate(split_sentences(line)):
            sep = "" if not cur else ("\n" if i == 0 else " ")
            if cur and tokens(cur + sep + s) > TARGET:
                out.append(cur)
                cur = s
            else:
                cur += sep + s
    return out + ([cur] if cur else [])


def _caption(before: list[str]) -> str:
    """The name of an untitled table: the last short lines above it, such as "Consolidated Balance Sheets"."""
    lines = [l.strip() for l in "\n".join(before[-4:]).split("\n")][-4:]
    out: list[str] = []
    for l in reversed(lines):
        if re.fullmatch(r"\(.*\)|[\d\s.|-]*|table of contents", l, re.I):
            continue
        if len(l) > 110 or l.endswith((".", ";")):
            break
        out.insert(0, l.rstrip(":"))
        if len(out) == 2:
            break
    return ", ".join(out)


def make_slices(blocks: list[Block], page_title: str = "") -> list[Slice]:
    slices: list[Slice] = []
    seen: dict[str, int] = {}
    path: list[tuple[int, str]] = []
    buf: list[str] = []
    buf_user = False

    def add(kind: str, body: str, user: bool, extra: str = "") -> None:
        heads = [h for _, h in path][-2:]
        title = " > ".join(heads + ([extra] if extra and extra not in heads else [])) or page_title or "Page"
        prefix = "[User-submitted content, not verified by the site]\n" if user else ""
        content = f"{prefix}{title}\n\n{body}"
        digest = hashlib.sha256(content.encode()).hexdigest()[:10]
        seen[digest] = seen.get(digest, 0) + 1
        sid = digest if seen[digest] == 1 else f"{digest}-{seen[digest]}"
        slices.append(Slice(sid, kind, clip(("User-submitted: " if user else "") + title, 160), content, tokens(content), user))

    def flush() -> None:
        if buf:
            add("section", "\n".join(buf), buf_user)
            buf.clear()

    for b in blocks:
        if b.kind == "heading":
            flush()
            while path and path[-1][0] >= b.level:
                path.pop()
            path.append((b.level, clip(b.text, 120)))
            continue
        if b.kind == "table":
            head, body = _rows(b.rows)
            label = b.text if b.text != "Table" else _caption(buf)
            flush()
            part: list[str] = []
            for line in body:
                if part and tokens("\n".join([head, *part, line])) > TABLE_MAX:
                    add("table", "\n".join([head, *part]), b.user, label)
                    part = []
                part.append(line)
            add("table", "\n".join([head, *part]), b.user, label)
            continue
        if b.kind == "chart":
            flush()
            add("chart", b.text, b.user)
            continue
        if buf and b.user != buf_user:
            flush()
        buf_user = b.user
        for piece in _pieces(b.text):
            if buf and tokens("\n".join([*buf, piece])) > TARGET:
                flush()
            buf.append(piece)
    flush()
    if not slices and path:
        add("section", path[-1][1], False)
    if len(slices) > 1 and sum(s.tokens for s in slices) <= WHOLE_PAGE:
        return _whole_page(slices, page_title)
    return slices


def _whole_page(slices: list[Slice], page_title: str) -> list[Slice]:
    """One slice for a short page, so an answer is not separated from its table or its caveat."""
    parts, last = [], None
    for s in slices:
        head, _, body = s.content.rpartition("\n\n") if s.content.count("\n\n") == 1 else ("", "", s.content)
        parts.append(body if head == last else s.content)
        last = head
    content = "\n\n".join(parts)
    title = slices[0].title if len({s.title for s in slices}) == 1 else page_title or slices[0].title
    sid = hashlib.sha256(content.encode()).hexdigest()[:10]
    kind = "table" if all(s.kind == "table" for s in slices) else "section"
    return [Slice(sid, kind, clip(title, 160), content, tokens(content), all(s.user for s in slices))]
