"""Dates, trust and "has this been replaced" signals, each with a stated reason."""
from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser

from .clean import Cleaned, split_sentences
from .search import iso_date

MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_M = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
STAMP = re.compile(r"(?:last\s+)?(?:updated|modified|revised|reviewed|published|posted|effective)\s*(?:on|:|date)?\s*:?\s*", re.I)
OUTDATED = re.compile(
    r"(?:this|the|these)\s+(?:is\s+(?:the\s+)?)?(?:page|document|documentation|docs|version|guide|article|notice|ordinance|section|tutorial|policy|release|edition|schedule|standard|post|rules?|information|text|terms|rates|figures)\b(?:[^.\n]|\.(?=\w)){0,60}"
    r"(?:superseded|replaced by|has been replaced|out of date|outdated|obsolete|no longer (?:\w+ )?(?:current|maintained|valid|applies|in (?:force|effect))|archived|deprecated|repealed|withdrawn|expired|lapsed|(?:has|have) since (?:changed|been (?:changed|replaced|updated|revised))|stopped appl|ceased to|(?:is|are) not (?:current|up to date))"
    r"|\b(?:below|above|on this page|shown here|listed here)\b(?:[^.\n]|\.(?=\w)){0,80}\b(?:since (?:changed|been (?:changed|replaced|updated|revised))|no longer (?:appl|valid|current|correct)|out of date)"
    r"|\b(?:newer|more recent|updated|later|current) (?:version|edition|copy|revision) of (?:this|these) [^.\n]{0,40}(?:available|exists|published|found|here)|\b(?:kept|retained|preserved|left (?:online|here|up)|provided)\b[^.\n]{0,30}\b(?:histor\w+|archiv\w+)|\bfor historical (?:reference|purposes|interest)"
    r"|^(?:superseded|archived|deprecated|obsolete|withdrawn|repealed)\b|\bsuperseded by\b|you are (?:viewing|reading) (?:an? )?(?:old|archived|previous|outdated)", re.I)
AFFILIATE = re.compile(r"affiliate (?:links?|commission|partner|disclosure)|we (?:may )?earn (?:a |an )?(?:small )?(?:commission|fee)|sponsored (?:post|content|placement)|as an amazon associate", re.I)
FIRST_HAND = re.compile(r"\b(?:we|i)\s+(?:ran|tested|measured|benchmarked|timed|recorded|deployed|instrumented)\b|\bour (?:tests?|measurements?|benchmark|results|data)\b|\braw data\b|\bmethodology\b", re.I)
LISTICLE = re.compile(r"\b(?:top|best)\s+\d+\b|\b\d+\s+best\b|\bultimate guide\b", re.I)
OFFICIAL = re.compile(r"^static\.case\.law$|\.(?:gov|mil|int)(?:\.[a-z]{2})?$|\.(?:gov|gob|nic)\.[a-z]{2}$|^(?:docs|developers?|support|help|status|api)\.", re.I)


def written_date(text: str) -> str | None:
    text = text.strip()
    if m := re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", text):
        y, mo, d = map(int, m.groups())
    elif m := re.match(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+{_M},?\s+(\d{{4}})", text, re.I):
        y, mo, d = int(m[3]), MONTHS[m[2].lower()], int(m[1])
    elif m := re.match(rf"{_M}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})", text, re.I):
        y, mo, d = int(m[3]), MONTHS[m[1].lower()], int(m[2])
    else:
        return None
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def page_date(html: str, cleaned: Cleaned) -> str | None:
    """Date the page was last changed, else published. Future dates and guesses are not used."""
    tree = LexborHTMLParser(html)
    modified, published = [], []
    for m in tree.css("meta[content]"):
        a = m.attributes
        name = (a.get("property") or a.get("name") or a.get("itemprop") or a.get("http-equiv") or "").lower()
        if re.search(r"modif|updated|revised", name):
            modified.append(a.get("content"))
        elif re.search(r"publish|^date$|dc\.date|datecreated|issued", name):
            published.append(a.get("content"))
    for s in tree.css('script[type="application/ld+json"]'):
        raw = s.text(deep=True) or ""
        modified += re.findall(r'"dateModified"\s*:\s*"([^"]+)"', raw)
        published += re.findall(r'"datePublished"\s*:\s*"([^"]+)"', raw)
    body = cleaned.text
    for m in STAMP.finditer(body):
        if d := written_date(body[m.end():m.end() + 30]):
            (modified if re.search("updat|modif|revis", m.group(), re.I) else published).append(d)
    if not modified and not published and len(times := tree.css("time[datetime]")) and len(times) <= 3:
        published += [t.attributes.get("datetime") for t in times]
    today = date.today().isoformat()
    for group in (modified, published):
        good = [d for d in map(iso_date, group) if d and "1990" < d <= today]
        if good:
            return good[0]
    return None


def outdated_notice(cleaned: Cleaned) -> str | None:
    """The page's own sentence saying it has been replaced, if it has one near the top."""
    for b in cleaned.blocks[:14]:
        if b.user or b.kind == "table" or len(b.text) > 900:
            continue
        for s in split_sentences(b.text):
            if OUTDATED.search(s):
                return s
    return None


def shingles(text: str) -> set[int]:
    words = re.findall(r"\w+", text.lower())[:3000]
    return {hash(tuple(words[i:i + 6])) for i in range(len(words) - 5)}


def trust_score(url: str, cleaned: Cleaned, copied: bool = False) -> tuple[float, list[str]]:
    host = urlsplit(url).hostname or ""
    score, why = 0.6, []
    own = "\n".join(b.text for b in cleaned.blocks if not b.user)
    if OFFICIAL.search(host):
        score += 0.2; why.append("official source")
    if FIRST_HAND.search(own):
        score += 0.15; why.append("first-hand data")
    paid = sum("sponsored" in rel for _, _, rel in cleaned.links)
    if AFFILIATE.search(own) or paid >= 2:
        score -= 0.25; why.append("earns from its links")
    if LISTICLE.search(cleaned.title):
        score -= 0.1; why.append("list article")
    if copied and score < 0.6:  # A mirror of an original document is not spam; a paid list that copies others is.
        score -= 0.2; why.append("repeats text found on other results")
    if any(w["code"] == "injection" for w in cleaned.warnings):
        score -= 0.3; why.append("contained planted instructions")
    if outdated_notice(cleaned):
        score -= 0.25; why.append("says it has been replaced")
    return round(min(max(score, 0.05), 0.98), 2), why
