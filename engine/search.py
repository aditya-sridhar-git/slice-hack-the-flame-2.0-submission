"""Candidate links: a supplied site search, or Tavily for the open web."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, quote, quote_plus, unquote, urlencode, urljoin, urlsplit, urlunsplit

import httpx

from selectolax.lexbor import LexborHTMLParser

from .clean import main_content, squash
from .fetch import Fetched

TAVILY = "https://api.tavily.com/"


@dataclass
class Hit:
    url: str
    title: str = ""
    snippet: str = ""
    date: str | None = None


def canonical(url: str) -> str:
    p = urlsplit(url)
    path = re.sub(r"/index\.(?:html?|md|php)$", "/", p.path or "/")
    q = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not re.match(r"utm_|fbclid|gclid|refe?r?(?:rer)?$", k)])
    return urlunsplit((p.scheme, p.netloc.lower().rpartition("@")[2], path, q, ""))


def iso_date(value) -> str | None:
    if not value:
        return None
    s = str(value).strip()
    if m := re.match(r"(\d{4})-(\d{2})-(\d{2})", s):
        try:
            return date(*map(int, m.groups())).isoformat()
        except ValueError:
            return None
    try:
        return parsedate_to_datetime(s).date().isoformat()
    except (ValueError, TypeError):
        return None


class Tavily:
    def __init__(self, key: str, client: httpx.AsyncClient | None = None):
        self.key, self.client = key, client or httpx.AsyncClient()

    async def search(self, query: str, max_age_days: int | None, seconds: float, domain: str | list[str] | None = None) -> list[Hit]:
        body: dict = {"query": query[:390], "max_results": 10, "include_published_date": True}
        if domain:
            body["include_domains"] = [domain] if isinstance(domain, str) else domain
        if max_age_days:
            body["start_date"] = (date.today() - timedelta(days=max_age_days)).isoformat()
        r = await self.client.post(TAVILY + "search", headers={"Authorization": f"Bearer {self.key}"}, json=body, timeout=seconds)
        r.raise_for_status()
        return [Hit(x["url"], squash(x.get("title", "")), squash(x.get("content", "")), iso_date(x.get("published_date"))) for x in r.json().get("results", [])]

    async def extract(self, url: str, seconds: float) -> str:
        r = await self.client.post(TAVILY + "extract", headers={"Authorization": f"Bearer {self.key}"}, json={"urls": [url]}, timeout=seconds)
        r.raise_for_status()
        results = r.json().get("results", [])
        return results[0].get("raw_content") or "" if results else ""


_REGISTRY = {"co", "com", "org", "net", "gov", "govt", "gob", "gouv", "go", "ac", "edu", "or", "ne", "nic", "mil", "sch", "ltd", "plc", "nhs"}  # Names under a country's ending that belong to nobody in particular.


def owner_of(host: str) -> str:
    """The part of a host name that somebody owns: docs.fly.io -> fly.io, www.acme.co.uk -> acme.co.uk."""
    parts = host.split(".")
    return ".".join(parts[-(3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in _REGISTRY else 2):])


def own_site(query: str, hits: list[Hit]) -> str | None:
    """The website named after the subject of the query, if the search found one: cloudflare.com for "Cloudflare Workers"."""
    words = {w for w in re.findall(r"[a-z0-9-]{4,}", query.lower())}
    for h in hits:
        owner = owner_of(urlsplit(h.url).hostname or "")
        if "." in owner and owner.split(".")[0] in words:
            return owner
    return None


def named_site(query: str) -> str | None:
    """The website of the public body that the question itself names: a national agency, or the foundation behind a prize."""
    if re.search(r"\bNobel\b", query):
        return "nobelprize.org"
    if m := re.search(r"(?<![@\w./-])(?:www\.)?((?:[a-z0-9-]+\.)+(?:org|com|net|dev|io|gov|edu))\b(?![\w/])", query):
        return m[1]  # "ruby-lang.org announcement" says itself where to look.
    if m := re.search(r"\b((?:[A-Z][a-z]+ (?:and |of |the )*){1,4}(?:Service|Administration|Agency|Bureau|Survey))\b", query):
        initials = "".join(w[0] for w in m[1].split() if w[0].isupper()).lower()
        if len(initials) >= 3:
            return f"{initials}.gov"
    m = re.search(r"\b(NASA|NOAA|USGS|NIST|CDC|FDA|EPA|NIH)\b", query)
    return f"{m[1].lower()}.gov" if m else None


def facts_pages(urls: list[str]) -> dict[str, str]:
    """For the pages on a prize winner, the one that states birth, prize, year and reason together: /1901/gem/biographical/ -> /1901/gem/facts/.

    A speech or press release belongs to the prize and not to one person; there the summary does the same."""
    out: dict[str, str] = {}
    for u in urls:
        m = re.match(r"(https://www\.nobelprize\.org/prizes/[\w-]+/\d{4}/)([\w-]+)(?:/([\w-]+))?/?(?:[?#]|$)", u)  # Searches list addresses with and without the last slash.
        if not m or m[3] == "facts" or m[2] == "summary":
            continue
        if not m[3] and re.search(r"speech|press|presentation|information|illustrated|announcement|video|perspectives", m[2]):
            out[u] = m[1] + "summary/"
        else:
            out[u] = f"{m[1]}{m[2]}/facts/"
    return out


def price_pages(query: str, urls: list[str], owner: str) -> list[str]:
    """Where a maker keeps the prices of one product, from the address of another page on it: docs.acme.com/run/quotas -> acme.com/run/pricing."""
    words, out = set(re.findall(r"[a-z0-9]{3,}", query.lower())), []
    for u in urls:
        p = urlsplit(u)
        host = re.sub(r"^(?:docs?|developers?|support|help)\.(?=[^.]+\.[^.]+)", "", p.hostname or "")
        part = next((x for x in p.path.split("/")[:3] if x.lower() in words), None)
        if part and same_owner(host, owner) and (v := f"https://{host}/{part}/pricing") not in out:
            out.append(v)
    return out[:2]


def tidy(url: str) -> str:
    """The address to cite: no jump-to-section or tracking leftovers. Keeps "#/" and "#!" addresses, which some sites need."""
    p = urlsplit(url)
    query = "&".join(x for x in p.query.split("&") if x and not re.match(r"(?:utm_\w+|utm|gclid|fbclid|refe?r?(?:rer)?)=", x, re.I))
    return urlunsplit((p.scheme, p.netloc, p.path, query, p.fragment if p.fragment[:1] in ("/", "!") else ""))


def original_address(url: str) -> str:
    """The live article behind a mirror or an alternative address of the encyclopedia, so one page is not listed three times."""
    # The raw text copy a manual keeps beside each page: the page itself is the one to cite.
    url = re.sub(r"/index\.md$", "/", url)
    url = re.sub(r"^(https://docs\.aws\.amazon\.com/.+)\.md$", r"\1.html", re.sub(r"^(https://(?:docs\.)?cloud\.google\.com/.+)\.md\.txt$", r"\1", url))
    # A registry is one page of tables; its text, XML and CSV files are copies of it for programs.
    url = re.sub(r"^(https?://www\.iana\.org/assignments/[^/?#]+)/[^/?#]+\.(?:txt|xml|xhtml|csv)$", r"\1", url)
    url = re.sub(r"^(https://docs\.aws\.amazon\.com)/en_[a-z]{2}/", r"\1/", url)
    # "en.wikipedia.org/wiki/de:Name" leads to the German edition.
    url = re.sub(r"^https?://[a-z]{2,3}\.(?:m\.)?wikipedia\.org/wiki/([a-z]{2}):(?=[^_\s])", r"https://\1.wikipedia.org/wiki/", url)
    p = urlsplit(url)
    if "@" in p.netloc:  # Somebody's name and password in a link are not ours to use or pass on.
        p = p._replace(netloc=p.netloc.rpartition("@")[2])
        url = urlunsplit(p)
    if "//" in p.path and "http" not in p.path:
        p = p._replace(path=re.sub(r"/{2,}", "/", p.path))
        url = urlunsplit(p)
    host = p.netloc.lower()
    lang = re.match(r"([a-z]{2,3})\.(?:m\.)?wikipedia(?:\.org$|-on-ipfs\.org$)", host)
    if not lang:
        return url
    if m := re.match(r"/api/rest_v1/page/(?:summary|html|mobile-html)/([^/]+)$", p.path):  # The data behind an article.
        p = p._replace(path=f"/wiki/{m[1]}")
    name = p.path.removeprefix("/wiki/") if p.path.startswith("/wiki/") else dict(parse_qsl(p.query)).get("title", "") if p.path.startswith("/w/index.php") else ""
    return f"https://{lang[1]}.wikipedia.org/wiki/{quote(unquote(name).replace(' ', '_'), safe=chr(39) + '/:(),_-.!*')}" if name else url


_LANGUAGE = re.compile(r"/(?:ar|bg|cs|da|de|el|es|et|fa|fi|fr|he|hi|hr|hu|id|it|ja|ko|nl|no|pl|pt|ro|ru|sk|sl|sr|sv|th|tr|uk|vi|zh)(?:[-_][a-z]{2,4}){0,2}(?=/)", re.I)


def event_article(query: str) -> str | None:
    """The encyclopedia article on an event the question names with its year: "2014 FIFA World Cup", or "FIFA World Cup 2014"."""
    word = r"[A-Z][\w'-]*"
    m = re.search(rf"\b((?:18|19|20)\d\d)((?: {word}){{2,6}})", query) or re.search(rf"((?:\b{word} ){{2,6}})((?:18|19|20)\d\d)\b", query)
    if not m:
        return None
    year, name = (m[1], m[2]) if m[1][0].isdigit() else (m[2], m[1])
    return f"https://en.wikipedia.org/wiki/{quote('_'.join([year, *name.split()]))}"


def english_edition(url: str) -> str | None:
    """The English address of a page that is served per language: docs.example.org/fr/setup -> docs.example.org/en/setup, setup?hl=fr -> setup."""
    p = urlsplit(url)
    if re.search(r"(?:^|&)hl=(?!en)", p.query):
        return urlunsplit((p.scheme, p.netloc, p.path, re.sub(r"(?:^|&)hl=[^&]*", "", p.query).lstrip("&"), ""))
    m = _LANGUAGE.match(p.path)
    return urlunsplit((p.scheme, p.netloc, ("/en-us" if p.netloc.endswith("microsoft.com") else "/en") + p.path[m.end():], p.query, "")) if m else None


def page_behind(url: str) -> str | None:
    """The page itself, for the plain-text copy that many manuals keep beside it: docs.example.org/limits.md -> docs.example.org/limits. On a site for program code the file is the page."""
    p = urlsplit(url)
    if not p.path.lower().endswith(".md") or re.search(r"(?:^|\.)(?:github|githubusercontent|gitlab|bitbucket|codeberg|huggingface|sourceforge)\.|(?:^|\.)git\b", p.netloc.lower()) or re.search(r"/(?:blob|raw|tree|src)/", p.path):
        return None
    return urlunsplit((p.scheme, p.netloc, re.sub(r"(?<=/)index$", "", p.path[:-3], flags=re.I), "", ""))


_SOCIAL = re.compile(r"(?:^|\.)(?:instagram|facebook|tiktok|pinterest|quora|threads|snapchat|scribd|slideshare|answers|brainly|coursehero)\.(?:com|net|in)$|(?:^|\.)(?:pinterest\.[a-z.]+|x\.com|twitter\.com|vk\.com)$", re.I)


def behind_the_scenes(url: str) -> bool:
    """A page of the encyclopedia that is not an article: the talk about one, somebody's drafts, the history of its edits."""
    p = urlsplit(url)
    return (p.hostname or "").endswith("wikipedia.org") and bool(re.match(r"/wiki/(?:(?:User|Wikipedia|WP|File|Template|Help|Category|Draft|Module|MediaWiki|Portal|Book)(?:[_ ]talk)?|Talk|Special):[^_\s]", unquote(p.path), re.I))


def poor_source(url: str, title: str = "") -> bool:
    """A post, an upload or raw data for programs: seldom what a reader can cite while an ordinary page says the same."""
    p = urlsplit(url)
    host = p.hostname or ""
    return bool(_SOCIAL.search(host) or re.match(r"(?:api|cdn|static|raw)\.", host) and not re.search(r"(?:docs?|reference|help|guide)", f"{p.path} {title}", re.I))


def same_owner(a: str, b: str) -> bool:
    """blog.acme.com and docs.acme.com belong together; a.co.uk and b.co.uk do not."""
    return owner_of(a) == owner_of(b)


def is_preview(host: str) -> bool:
    """A copy of a site that is still being worked on: preview.acme.com, docs-staging.acme.com. The ending does not count: go.dev is the real site of Go."""
    return re.search(r"(?:^|[.-])(?:preview|staging|stage|dev|test|beta|canary)\.", host.rpartition(".")[0] + ".", re.I) is not None


PART = re.compile(r"^(.*?(?:[_-]|/page/|[?&](?:page|p|part)=))(\d{1,2})(/?)$")


def missing_parts(urls: list[str], limit: int = 12) -> list[str]:
    """When a search returns some numbered parts of one document (x_1, x_2, x_5), the parts it skipped."""
    groups: dict[tuple[str, str], set[int]] = {}
    for u in urls:
        if m := PART.match(u):
            groups.setdefault((m[1], m[3]), set()).add(int(m[2]))
    out: list[str] = []
    for (head, tail), seen in groups.items():
        if len(seen) >= 2:
            out += [f"{head}{n}{tail}" for n in range(1, min(max(seen) + 2, 21)) if n not in seen]
    return out[:limit]


def other_editions(urls: list[str], wanted: str, limit: int = 4) -> list[str]:
    """The same address for the year that is wanted: conf.org/2026/program when the question is about 2025."""
    years = set(re.findall(r"\b20\d\d\b", wanted))
    out: list[str] = []
    for u in urls:
        there = re.findall(r"(?<!\d)20\d\d(?!\d)", u)
        # One year only, and no month or day after it: dated article addresses do not have twins.
        if len(there) != 1 or there[0] in years or re.search(there[0] + r"[-/]\d", u):
            continue
        out += [v for y in sorted(years) if (v := u.replace(there[0], y)) not in urls and v not in out]
    return out[:limit]


def site_search_url(template: str, query: str) -> str:
    q = quote_plus(query)
    for mark in ("{query}", "{q}", "{searchTerms}", "%s"):
        if mark in template:
            return template.replace(mark, q)
    p = urlsplit(template)
    pairs = parse_qsl(p.query, keep_blank_values=True)
    empty = next((i for i, (k, v) in enumerate(pairs) if not v or k in ("q", "query", "s", "search")), None)
    if empty is None:
        pairs.append(("q", query))
    else:
        pairs[empty] = (pairs[empty][0], query)
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(pairs), ""))


def parse_site_results(page: Fetched) -> list[Hit]:
    """Read a site's own search results, whether it answers in JSON or HTML."""
    hits: list[Hit] = []
    if "json" in page.content_type or page.text.lstrip()[:1] in "[{":
        try:
            data = json.loads(page.text)
        except ValueError:
            return []

        def walk(node) -> None:
            if isinstance(node, dict):
                link = next((node[k] for k in ("url", "link", "href", "path") if isinstance(node.get(k), str)), None)
                if link:
                    pick = lambda *ks: next((str(node[k]) for k in ks if node.get(k)), "")
                    hits.append(Hit(urljoin(page.url, link), squash(pick("title", "name", "heading")),
                                    squash(re.sub(r"<[^>]+>", " ", pick("snippet", "summary", "description", "content", "excerpt", "text"))),
                                    iso_date(pick("date", "updated", "modified", "published", "published_date", "updated_at"))))
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(data)
    else:
        here = canonical(page.url)
        tree = LexborHTMLParser(page.text)
        root = main_content(tree)
        for a in root.css("a[href]") if root else []:
            url, text = urljoin(page.url, a.attributes.get("href") or ""), squash(a.text(deep=True, separator=" "))
            if not text or not url.startswith("http") or canonical(url) == here or urlsplit(url).path == urlsplit(page.url).path and urlsplit(url).netloc == urlsplit(page.url).netloc \
                    or re.search(r"/(?:log-?in|sign-?in|sign-?up|register|logout)\b", urlsplit(url).path):
                continue
            box = a.parent  # The list item or card around the link holds its date and summary.
            while box is not None and box.parent is not None and box.tag not in ("li", "article", "tr") and len(box.parent.css("a[href]")) == 1:
                box = box.parent
            stamp = box.css_first("time[datetime]") if box is not None else None
            around = squash(box.text(deep=True, separator=" ")) if box is not None and len(box.css("a[href]")) <= 2 else ""
            hits.append(Hit(url, text, around[:500], iso_date(stamp.attributes.get("datetime")) if stamp else None))
    seen: set[str] = set()
    return [h for h in hits if not ((c := canonical(h.url)) in seen or seen.add(c))]
