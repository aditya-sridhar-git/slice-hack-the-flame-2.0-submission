"""find, inspect and open: the whole engine, independent of HTTP."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from collections import OrderedDict
from concurrent.futures import Executor
from dataclasses import dataclass, field
from datetime import date, timedelta
from urllib.parse import urljoin, urlsplit

from .clean import Block, Cleaned, clean_html, is_live_instruction, looks_like_instruction, split_sentences, squash
from .contracts import Account, EngineError, FindRequest, InspectRequest, OpenRequest, add_warning, clip
from .facts import edition_wanted, Fact, about_version, birthplace, born_in, names_subject, one_version, pages_for_version, product_of, reputable, same_edition, same_page_of, series_asked
from .fetch import Fetched, Fetcher
from .llm import Gemini, LLMUnavailable
from .needs import TOLD_BY_OTHERS, Need, by_facts, candidates, guess, is_maker, job_of, maker_hosts, names_a_product, other_edition, siblings, source_worth, standard_needs
from .rank import adds_what_is_missing, defines, made_for, keyword_rank, merge, named_tables, rows_asked, rows_explained, subject_table, subject_tables, terms, vector_rank
from .roles import Roles, standing_page, subject, usual_for, with_figures
from .caselaw import CaseLaw
from .encyclopedia import Encyclopedia, people_named
from .court import court_opinion
from .filings import Filings, filing_title
from .search import behind_the_scenes, english_edition, event_article, facts_pages, is_preview, named_site, original_address, other_editions, owner_of, page_behind, poor_source, price_pages, own_site, missing_parts, same_owner, tidy, Hit, Tavily, canonical, parse_site_results, site_search_url
from .standards import Standards, cited
from .slice import Slice, excerpt, focus, make_slices, tokens
from .trust import written_date, OFFICIAL, outdated_notice, page_date, shingles, trust_score

log = logging.getLogger("engine")
OUTLINE_MAX = 6  # Passages listed after the best one. The rest are one more inspect away.
RESULTS_MAX = 5
BACK_MATTER = re.compile(r"(?:^|> )(?:references|notes|footnotes|external links|see also|further reading|bibliography|sources|citations|edit links|table of contents|- \S+)\b[^>]*$", re.I)
DATED = re.compile(r"\b(?:releas\w*|dates?|when|announc\w*|published|launch\w*|first|initial)\b", re.I)
ANY_DATE = re.compile(r"\b(?:19|20)\d\d-\d\d-\d\d\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (?:\d{1,2}(?:st|nd|rd|th)?,? )?(?:19|20)\d\d\b", re.I)
DOCUMENT = re.compile(r"\b(?:10-[KQ]|20-F|8-K|v\.|versus|RFC|PEP|proceedings|release notes?|changelog|API|docs?|documentation)\b", re.I)  # Questions about one kind of document, not general knowledge.
CHOICES = 18  # Passages Gemini chooses from when a page is inspected.
BUNDLE_MAX, BUNDLE_WITH_TABLES, BUNDLE_FOR_ROLE = 700, 900, 1300  # tokens; a role comes with several questions at once
FIND_SECONDS = 16.5
ROWS_FROM = 250  # tokens; a table smaller than this is returned whole.
READ_SECONDS = 25  # One download may take this long, however little time the call that started it has.
WALL = re.compile(r"(?:sign|log)[ -]?in (?:to|or (?:register|sign up|create)|required)|(?:must|need to|have to|please) (?:be )?(?:sign|log)(?:ged|ed)?[ -]?in|login required|members? only|authentication required|subscribe to (?:continue|read)", re.I)


@dataclass
class Doc:
    url: str
    title: str
    slices: list[Slice]
    warnings: list[dict]
    date: str | None = None
    cleaned: Cleaned | None = None
    html_links: list = field(default_factory=list)
    walled: bool = False
    made: float = field(default_factory=time.monotonic)

    @property
    def text(self) -> str:
        return "\n".join(s.content for s in self.slices)


def is_login_wall(page: Fetched, cleaned: Cleaned | None = None) -> bool:
    if page.status in (401, 407):
        return True
    if "html" not in page.content_type:
        return False
    path = urlsplit(page.url).path.lower()
    if not cleaned:
        if not (WALL.search(page.text) or re.search(r"type\s*=\s*[\"']?password", page.text, re.I)):
            return False
        cleaned = clean_html(page.text)
    size = len(cleaned.text)
    password = re.search(r"<input[^>]+type\s*=\s*[\"']?password", page.text, re.I)
    # A sign-in box beside real content is an ordinary page with a login corner.
    if password and (size < 600 or (size < 1500 and WALL.search(cleaned.text + " " + cleaned.title))):
        return True
    if size < 1200 and WALL.search(cleaned.text + " " + cleaned.title):
        return True
    return size < 1500 and bool(re.search(r"/(?:log-?in|sign-?in|auth)\b", path))


def markdown_blocks(text: str) -> list[Block]:
    blocks: list[Block] = []
    para: list[str] = []
    rows: list[list[str]] = []

    def flush() -> None:
        if rows:
            blocks.append(Block("table", "Table", rows=list(rows)))
            rows.clear()
        body = "\n".join(para).strip()
        if body:
            blocks.append(Block("text", body))
        para.clear()

    for line in text.split("\n"):
        if m := re.match(r"(#{1,6})\s+(.+)", line):
            flush()
            blocks.append(Block("heading", squash(m[2]).strip("#* "), level=len(m[1])))
        elif re.match(r"\s*\|.*\|\s*$", line):
            if para:
                flush()
            if not re.fullmatch(r"[\s|:\-]+", line):
                rows.append([c.strip() for c in line.strip().strip("|").split("|")])
        elif not line.strip():
            flush()
        else:
            if rows:
                flush()
            para.append(line.rstrip())
    flush()
    return [b for b in blocks if b.kind != "table" or len(b.rows) > 1]


def address_to_cite(asked: str, reached: str) -> str:
    """Where a page really is, after redirects on its own site, or to the same path on the site's new host. Any other host may be a login or an advert."""
    a, b = urlsplit(asked), urlsplit(reached)
    same_host = (a.hostname or "").removeprefix("www.") == (b.hostname or "").removeprefix("www.")
    moved = len(a.path.strip("/")) > 0 and re.sub(r"(?:\.html?)?/?$", "", a.path) == re.sub(r"(?:\.html?)?/?$", "", b.path) and b.scheme == "https"
    return reached if same_host or moved else asked


def article_address(page: Fetched) -> str:
    """The encyclopedia serves an article under every old or alternative name; its own link says which is the real one.

    Not for other sites: a manual for an old version calls the newest version's page the main one, and that is another page; and a page
    must never pass its text off as another site's."""
    host = urlsplit(page.url).hostname or ""
    if (m := re.search(r"<link\b[^>]*\brel=[\"']canonical[\"'][^>]*>", page.text)) and (h := re.search(r"\bhref=[\"']([^\"']+)", m[0])):
        says = urlsplit(h[1])
        if host.endswith(".wikipedia.org") and says.hostname == host:
            return original_address(h[1])
        # A trial copy that a site shows to some visitors: /s/server-side-test/variant-b/run/pricing/ says it is /run/pricing/.
        if says.hostname == host and says.scheme == "https" and len(says.path.strip("/")) > 1 and re.search(r"/[^/]*(?:server-side-test|ab-?test|experiment|variant)[^/]*/", urlsplit(page.url).path, re.I) \
                and not re.search(r"test|experiment|variant", says.path, re.I):
            return h[1]
    return page.url


def build_doc(page: Fetched) -> Doc:
    html = "html" in page.content_type or bool(re.match(r"\s*<(?:!doctype|html)", page.text[:300], re.I))
    if html:
        cleaned = clean_html(page.text)
        if len(cleaned.text) > 20000 and (named := filing_title(cleaned.text)):
            cleaned.title = named
        when = page_date(page.text, cleaned)
    else:
        text = page.text
        if "markdown" in page.content_type:  # Emphasis marks would break an exact quotation.
            text = re.sub(r"(?<![\w*])(\*{1,3}|_{1,3})(?=\S)(.+?)(?<=\S)\1(?![\w*])", r"\2", text)
            text = re.sub(r"!?\[([^\]]*)\]\([^)\s]*\)", r"\1", text)
        if "json" in page.content_type:
            try:
                text = json.dumps(json.loads(text), indent=1, ensure_ascii=False)
            except ValueError:
                pass
        warnings: list[dict] = []
        blocks = []
        for b in markdown_blocks(text):
            if is_live_instruction(b.text):
                add_warning(warnings, "injection", "Text on this page that gives orders to AI agents was withheld.")
            else:
                blocks.append(b)
        title = next((b.text for b in blocks if b.kind == "heading"), "")
        opinion = court_opinion(text) if not title else None
        if not title and (named := filing_title(text)):
            title = named
        elif opinion:
            title = opinion[0]
        elif not title:  # Plain text and PDFs: the opening lines say what the document is; a file name does not.
            opening = [l for l in text[:1500].split("\n") if len(l.strip()) > 3][:14]
            title = clip(re.sub(r"[_*\s]+", " ", " ".join(opening)).strip(), 220) if "json" not in page.content_type else urlsplit(page.url).path.rsplit("/", 1)[-1]
        cleaned = Cleaned(title, blocks, warnings, [], "\n".join(b.text for b in blocks))
        when = (written_date(opinion[1]) if opinion else None) or page_date("", cleaned)
    doc = Doc(article_address(page) if html else page.url, clip(cleaned.title, 200), make_slices(cleaned.blocks, cleaned.title), list(cleaned.warnings), when, cleaned)
    if page.partial:
        add_warning(doc.warnings, "partial", "This page is very large; only the first part was read.")
    if page.status in (404, 410):
        doc.slices = []
        add_warning(doc.warnings, "not_found", "The site says this page does not exist.")
    elif is_login_wall(page, cleaned):
        doc.slices, doc.walled = [], True
        add_warning(doc.warnings, "login_required", "This page needs a login. Its real content was not read, so do not treat it as empty.")
    else:
        if note := outdated_notice(cleaned):
            add_warning(doc.warnings, "outdated", note)
        if html and (m := next((s for b in cleaned.blocks if len(b.text) < 400 for s in split_sentences(b.text) if WALL.search(s)), None)) \
                and re.search(r"repl|comment|answer|content|thread|full|rest|read|view|see", m, re.I):
            add_warning(doc.warnings, "login_required", f"Part of this page is only shown after signing in: {m}")
    return doc


class Engine:
    def __init__(self, fetcher: Fetcher, tavily: Tavily | None, llm: Gemini | None, workers: Executor | None = None):
        self.workers = workers  # Parsing is heavy; separate processes keep simultaneous calls fast.
        if isinstance(fetcher, Fetcher):
            fetcher.workers = workers
        self.fetcher, self.tavily, self.llm = fetcher, tavily, llm
        self.roles = Roles(llm)
        self.docs: OrderedDict[str, Doc] = OrderedDict()
        self.encyclopedia = Encyclopedia(fetcher)
        self.indexes = [Filings(fetcher), CaseLaw(fetcher), Standards()]  # Public registers that find a named document directly.
        self.builds: OrderedDict[str, asyncio.Task] = OrderedDict()
        self.reading: OrderedDict[str, tuple[float, asyncio.Task]] = OrderedDict()  # Pages on their way, shared by every call that wants them.
        self.vectors: OrderedDict[str, list[float]] = OrderedDict()
        self.site_hosts: set[str] = set()  # Hosts given to us by a request; never sent to outside services.
        self.hints: OrderedDict[str, tuple[int, str]] = OrderedDict()  # url + query -> (place, what the role needs)
        self.picks: OrderedDict[str, list[str]] = OrderedDict()  # url + query -> the passages chosen while the results were ranked
        self.wanted: OrderedDict[str, list[Need]] = OrderedDict()  # url + query -> the facts the page is there for
        self.seen_urls: OrderedDict[str, set[str]] = OrderedDict()  # Open-web results -> words of the question that found them.
        self.trace: list[dict] = []
        self.version: OrderedDict[str, str] = OrderedDict()  # question -> the one version it turned out to be about

    async def prepare(self) -> None:
        """Everything slow that can be done before the first question."""
        await asyncio.gather(*([self.llm.warm_up()] if isinstance(self.llm, Gemini) else []), *(i.prepare() for i in self.indexes if hasattr(i, "prepare")), return_exceptions=True)

    # ---- Pages -------------------------------------------------------------

    @staticmethod
    def _key(url: str, account: Account | None) -> str:
        who = hashlib.sha256(account.model_dump_json().encode()).hexdigest() if account else ""
        return f"{who}|{url.split('#')[0]}"

    async def _read(self, url: str, account: Account | None, seconds: float) -> tuple[int, Doc, bool]:
        """Download and parse a page once, even if the call that asked for it runs out of time.

        find gives up on a slow filing after a few seconds; the inspect that follows then finds it nearly ready instead of starting again."""
        key = self._key(url, account)

        async def run() -> tuple[int, Doc, bool]:
            page = await self.fetcher.get(url, max(seconds, READ_SECONDS), account, is_login_wall)
            return page.status, await self._build(page), "<script" in page.text.lower()

        started, task = self.reading.get(key, (0.0, None))
        if task is None or (task.done() and (time.monotonic() - started > 300 or task.cancelled() or task.exception())):
            task = asyncio.create_task(run())
            task.add_done_callback(lambda t: t.cancelled() or t.exception())  # Nobody may be waiting for a failure any more.
            self.reading[key] = (time.monotonic(), task)
            while len(self.reading) > 200:
                self.reading.popitem(last=False)[1][1].cancel()
        done, _ = await asyncio.wait({task}, timeout=seconds)
        if not done:
            raise EngineError("internal", "The page took too long to load.")
        if self.reading.get(key, (0, None))[1] is task:  # From here on the page cache holds it.
            del self.reading[key]
        return task.result()

    async def load(self, url: str, account: Account | None = None, seconds: float = 8, outside_help: bool = True) -> Doc:
        key = self._key(url, account)
        if (doc := self.docs.get(key)) and time.monotonic() - doc.made < 300:
            return doc
        started = time.monotonic()
        host = urlsplit(url).hostname or ""
        failure: EngineError | None = None
        doc = None
        try:
            status, doc, scripts = await self._read(url, account, seconds)
            if status in (403, 429) or status >= 500:
                failure = EngineError("blocked" if status in (403, 429) else "internal", f"The site refused or failed to serve this page (HTTP {status}).")
            shell = not doc.walled and status < 400 and sum(s.tokens for s in doc.slices) < 60 and scripts
            if shell and not failure:
                failure = EngineError("unsupported", "This page only appears in a full browser.")
        except EngineError as e:
            if e.code in ("blocked", "not_found"):
                raise
            failure = e
        if failure and not (doc and doc.walled):
            left = seconds - (time.monotonic() - started) + 3
            rescued = None
            if outside_help and self.tavily and not account and host not in self.site_hosts and left > 1.5:
                rescued = await self._extract(url, left)
            if rescued:
                doc = rescued
            elif doc and doc.slices and failure.code == "unsupported":
                add_warning(doc.warnings, "partial", failure.message)
            else:
                raise failure
        doc.made = time.monotonic()
        self.docs[key] = doc
        if doc.url != url and (urlsplit(doc.url).hostname or "").endswith(".wikipedia.org"):
            self.docs[self._key(doc.url, account)] = doc  # find gives out this address, so the next call asks for it.
        while len(self.docs) > 400:
            self.docs.popitem(last=False)
        return doc

    async def _build(self, page: Fetched) -> Doc:
        if self.workers and len(page.text) > 1500:
            # A big page keeps being read even if this call runs out of time, so the next call finds it ready.
            key = hashlib.sha256(f"{page.url}|{page.status}|{page.text}".encode("utf-8", "replace")).hexdigest()
            if key not in self.builds:
                async def run() -> Doc:
                    return await asyncio.get_running_loop().run_in_executor(self.workers, build_doc, page)
                self.builds[key] = asyncio.create_task(run())
                while len(self.builds) > 200:
                    self.builds.popitem(last=False)
            doc = await asyncio.shield(self.builds[key])
            doc.made = time.monotonic()
            return doc
        return await asyncio.to_thread(build_doc, page)

    async def _extract(self, url: str, seconds: float) -> Doc | None:
        try:
            text = await self.tavily.extract(url, seconds)
        except Exception as e:  # Any failure here just means no fallback.
            log.info("extract failed: %s", type(e).__name__)
            return None
        if len(text) < 200:
            return None
        doc = await self._build(Fetched(url, 200, "text/markdown", text))
        add_warning(doc.warnings, "partial", "Read through a text extraction service because the site blocked a direct visit; hidden text could not be checked.")
        return doc

    # ---- Ranking -----------------------------------------------------------

    async def _embed(self, query: str, texts: list[str], seconds: float) -> tuple[list[float], list[list[float]]]:
        """Vectors for a question and for the passages it is compared with, in one request."""
        items = [("RETRIEVAL_QUERY", query), *(("RETRIEVAL_DOCUMENT", t) for t in texts)]
        keys = [hashlib.sha256((kind + t).encode()).hexdigest() for kind, t in items]
        missing = [i for i, k in enumerate(keys) if k not in self.vectors]
        found = await self.llm.embed([items[i][1] for i in missing], [items[i][0] for i in missing], seconds) if missing else []
        have = dict(zip(missing, found))
        out = [have.get(i) or self.vectors[k] for i, k in enumerate(keys)]
        for k, v in zip(keys, out):
            self.vectors[k] = v
        while len(self.vectors) > 20000:
            self.vectors.popitem(last=False)
        return out[0], out[1:]

    async def rank_slices(self, query: str, slices: list[Slice], seconds: float, shortlist: int = 24, vectors: bool = False) -> dict[int, float]:
        """Score slices by keyword, and by meaning too if asked: that is one more request."""
        if not query.strip():
            return {i: 1 / (i + 1) for i in range(len(slices))}
        words = await asyncio.to_thread(keyword_rank, query, [s.content for s in slices], [s.title for s in slices])
        chosen = words[:shortlist]
        if len(chosen) < shortlist:  # Slices that share no words with the question can still be about it.
            rest = [i for i in range(len(slices)) if i not in set(chosen)]
            chosen += rest[:: max(1, len(rest) // (shortlist - len(chosen)))][: shortlist - len(chosen)]
        near: list[int] = []
        if vectors and self.llm and seconds > 0.8 and len(slices) > 3:
            try:
                q, vs = await self._embed(query, [slices[i].content for i in chosen], seconds)
                near = await asyncio.to_thread(vector_rank, q, dict(zip(chosen, vs)))
            except LLMUnavailable:
                log.warning("No vectors; ranking by keywords only")
        return merge(words, near)

    # ---- find --------------------------------------------------------------

    async def _site_search(self, template: str, query: str, account: Account | None, seconds: float) -> list[Hit]:
        page = await self.fetcher.get(site_search_url(template, query), seconds, account, None)
        self.trace.append({"site_search": page.url, "status": page.status, "type": page.content_type, "body": page.text[:3000]})
        return parse_site_results(page) if page.status < 400 else []

    async def find(self, req: FindRequest, end: float = 0, corrected: tuple[str, list[str]] | None = None) -> dict:
        end = end or time.monotonic() + FIND_SECONDS
        left = lambda: end - time.monotonic()
        max_age = req.freshness.max_age_days if req.freshness else None
        if req.source:
            self.site_hosts.add(urlsplit(req.source.search_url).hostname or "")

        async def search(q: str, domain: str | list[str] | None = None) -> list[Hit]:
            try:
                if req.source:
                    return await self._site_search(req.source.search_url, q, req.account, min(6, left()))
                if not self.tavily:
                    return []
                return await self.tavily.search(q, max_age, min(7, left()), **({"domain": domain} if domain else {}))
            except Exception as e:
                log.warning("search failed: %s", type(e).__name__)
                return []

        async def lookup(index) -> list[Hit]:
            try:
                return await index.find(req.query, 7)
            except Exception as e:
                log.warning("index lookup failed: %s", type(e).__name__)
                return []

        async def about_it(names: list[str] | None = None) -> Hit | None:
            try:
                return await (self.encyclopedia.find(req.query, 4) if names is None else self.encyclopedia.first_of(names, 3))
            except Exception as e:
                log.warning("article lookup failed: %s", type(e).__name__)
                return None

        # These need no model, so they start at once; a search that waits for one is the first to be cut off when time runs short.
        named_by_query = named_site(req.query) if not (req.role or req.source) else None
        early = asyncio.create_task(search(req.query, named_by_query)) if named_by_query else None
        thing = asyncio.create_task(about_it()) if not (req.role or req.source or req.account) else None
        checks = standard_needs(req.role) if names_a_product(req.query) else ()
        # Asked by someone with a common job, "Acme launch review" is about Acme and what that job checks: the other words would only find reviews.
        first, named = asyncio.create_task(search(f"{subject(req.query)} {job_of(req.role).search}" if checks and not req.source else req.query)), [asyncio.create_task(lookup(i)) for i in self.indexes if not req.source]
        marks = [("start", left())]
        # What someone in this role has to know about a product or company, each a fact that a page can state.
        facts: list[Need] = []
        sites: list[str] = []  # The websites of the maker of that product.
        known: list[str] = []  # Addresses where the maker is said to state such facts.
        if checks:
            # What a common job always checks needs no model to work out, only where the maker of the product says it.
            places = {} if req.source else await self.roles.whereabouts(req.query)
            if not places.get("sites") and not req.source and left() > 13:  # Everything about the answer hangs on this, so it is worth a second try.
                places = await self.roles.whereabouts(req.query, 3) or places
            sites, page = places.get("sites") or maker_hosts(req.query, await first), job_of(req.role).page
            known = [u for u in places.get(page, []) if page == "prices" or u.split("#")[0] not in {p.split("#")[0] for p in places.get("prices", [])}]
            facts = list(standard_needs(req.role, places.get("runs_code", True))) if sites or (req.source or not places) and re.search(r"[A-Z]", req.query) else []  # No answer at all is not "no such product".
        if facts:
            needs, extra = "; ".join(n.fact for n in facts), [f"{self.roles.name(req.query)} {n.search}" for n in facts]
        else:
            needs, extra = await self.roles.plan(req.query, req.role, 5 if req.source else 2)
            asked_as = (req.query.lower().strip(), (req.role or "").strip().lower())
            facts, known = self.roles.facts.get(asked_as, []), [] if req.source else self.roles.pages.get(asked_as, [])
        if not req.role and not req.source:
            seen = await first
            needs, extra = corrected or await self.roles.resolve(req.query, [clip(f"- {h.title} ({urlsplit(h.url).hostname}): {h.snippet}", 420) for h in seen[:8] if not looks_like_instruction(h.snippet)])
        if thing and Fact(req.query).kind == "birth" and (names := people_named(req.query, needs, extra)):
            thing.cancel()  # The model worked out who is meant; that person has an article under one name or another.
            thing = asyncio.create_task(about_it(names))
        plain = " ".join(terms(req.query)[:6])
        # A site's own search is free and literal, so also try the bare words and the role itself.
        more = [f"{plain} {req.role}", plain, *(f"{plain} {w}" for w in terms(req.role)[:6])] if req.source and req.role else [plain] if req.source and plain != req.query.lower() else []
        found = await first
        # A product's own site states its facts first-hand, so look there for what this role needs.
        maker_of = self.roles.makers.get(req.query.lower().strip())
        own = (sites[0] if sites else maker_of if facts and maker_of else own_site(req.query, found) or maker_of) if req.role and extra and not req.source else None
        original_site = (named_site(req.query) or (self.roles.sites.get(req.query, "") if extra else "")) if not (req.role or req.source) else ""
        general = not (req.role or req.source or req.account or original_site and extra or any(h for t in named if t.done() for h in t.result()) or DOCUMENT.search(req.query))
        # Prices are seldom in the manual, so look at the whole site and not only at docs.example.com.
        manual_site = own or ""
        own = re.sub(r"^(?:docs?|developers?|support|help|learn|api|www)\.(?=[^.]+\.[^.]+)", "", own) if own else own
        if own and manual_site.removeprefix("www.") == own:  # The search tool keeps docs.acme.com apart from acme.com.
            manual_site = f"docs.{own}"
        own_searches = [extra[0], *(f"{subject(req.query)} {w}" for w in usual_for(req.role)[1][:1])] if own else []
        # Which version was the newest on a day is settled by a dated list of all of them.
        history = f"{product_of(req.query)} release history dates all versions" if product_of(req.query) and re.search(r"\bseries\b|\d\.x\b", req.query, re.I) and not (req.role or req.source or corrected) else ""
        # One slow search must not use up the time needed to read the pages.
        if facts:  # One search for each fact, on the maker's own site if it has one.
            sites = list(dict.fromkeys(sites or [manual_site, own, f"docs.{own}"]))[:5] if own else []
            asks = [*(search(q, None if TOLD_BY_OTHERS.search(n.fact) else sites) for n, q in zip(facts, extra)), *(search(q) for q in more)]
        else:
            asks = [*(search(q) for q in [*extra, *more, *([history] if history else [])]), *([search(q, own) for q in own_searches] if own else []),
                    *([search(f"{subject(req.query)} {'quotas limits' if w == 'limits' else w}", manual_site) for w in usual_for(req.role)[1][:1] if w != "pricing"] if own else []), *([search(extra[0] if extra else req.query, original_site)] if original_site and (extra or not early) else []),
                    # General knowledge: the encyclopedia is often missing from a web search.
                    *([search(req.query, "en.wikipedia.org")] if general else []),
                    # The person behind a description has an article of their own.
                    *([search(extra[0], "en.wikipedia.org")] if extra and not (req.role or req.source or req.account) and Fact(req.query).kind == "birth" else [])]
        also = [asyncio.create_task(c) for c in asks]
        if early:
            also.append(early)
        if also:
            await asyncio.wait(also, timeout=max(1, left() - 9.5))
        lists = [found, *(t.result() for t in also if t.done())]
        leads = [h for t in also[:len(facts)] if t.done() for h in t.result()[:2]]  # The best pages for each fact, which no other search may have found.
        for t in also:
            t.cancel()
        if req.source and not any(lists):  # Simple site searches often need fewer words.
            words = sorted(terms(req.query), key=len, reverse=True)[:4]
            lists += await asyncio.gather(*(search(w) for w in words))
        exact = [h for t in named for h in await t]
        exact_keys = [canonical(h.url) for h in exact]
        lists.insert(0, exact)
        marks.append(("searched", left()))
        hits: dict[str, Hit] = {}
        base: dict[str, float] = {}
        for hs in lists:
            for place, h in enumerate(hs[:12]):
                h.url = original_address(h.url)
                k = canonical(h.url)
                hits.setdefault(k, h)
                base[k] = base.get(k, 0) + 1 / (8 + place) + (0.5 if hs is exact else 0)
        for h in leads:
            base[canonical(h.url)] = base.get(canonical(h.url), 0) + 0.12
        searched = set(hits)  # Real pages, as opposed to addresses worked out below.
        guessed: list[str] = []
        for u in known:
            k = canonical(original_address(u))
            hits.setdefault(k, Hit(original_address(u)))
            base[k] = base.get(k, 0) + 0.25
            guessed.append(k)
        if not (req.role or req.source or exact) and (standard := cited([h.title for h in found[:10]], [h.url for h in found[:10]])):
            k = canonical(standard.url)  # The results are about one numbered standard: its publisher has the original.
            hits.setdefault(k, standard)
            base[k] = max(base.values(), default=0) + 0.1
            guessed.append(k)
            exact_keys.append(k)
        if own and not known and "pricing" in usual_for(req.role)[1]:
            for u in price_pages(req.query, [h.url for h in list(hits.values())], own):
                hits.setdefault(canonical(u), Hit(u))
                base[canonical(u)] = max(base.get(canonical(u), 0), 0.25)
                guessed.append(canonical(u))
        for k in list(hits):  # The released page behind a draft of it.
            if not req.source and "/draft/" in hits[k].url:
                live_copy = hits[k].url.replace("/draft/", "/", 1)
                hits.setdefault(canonical(live_copy), Hit(live_copy, hits[k].title))
                base[canonical(live_copy)] = max(base.get(canonical(live_copy), 0), base[k] + 0.01)
        if not (req.role or req.source) and re.search(r"\bproceedings\b", req.query, re.I):  # Volume 1 beside a side volume.
            for u in [hits[k].url for k in list(hits) if re.search(r"-short\.\d+(?:\.pdf)?/?$", hits[k].url)][:2]:
                k = canonical(u.replace("-short.", "-long."))
                side = re.sub(r"Volume 2: Short", "Volume 1: Long", hits[canonical(u)].title)
                hits.setdefault(k, Hit(u.replace("-short.", "-long."), side, side))
                base[k] = max(base.get(k, 0), 0.25)
                guessed.append(k)
        asked_for = re.sub(r"\b(?:before|after|prior to|preceding|since|than|from)\s+(?:\w+\s+)?\d+(?:\.\d+)+", " ", req.query, flags=re.I)  # "The release before 24.04" is not 24.04.
        about = one_version(*extra[:1], needs, asked_for) if not (req.role or req.source) and re.search(r"\breleas\w*\b|\bversions?\b|\bseries\b|\bLTS\b|\d\.x\b", req.query, re.I) else None
        if about and Fact(req.query, about):
            for u in same_page_of(about, [*(hits[k].url for k in sorted(hits, key=lambda k: -base[k])[:14]), *(u for u in self.seen_urls if original_site and same_owner(urlsplit(u).hostname or "", original_site))]):
                hits.setdefault(canonical(u), Hit(u))
                base[canonical(u)] = max(base.get(canonical(u), 0), 0.2)
                guessed.append(canonical(u))
        if needs and not req.role:
            # Pages seen for a closely related question count too: this year's file leads to last year's.
            asked = set(terms(req.query))
            related = [u for u, words in self.seen_urls.items() if len(asked & words) >= 0.6 * len(asked)]
            for u in other_editions([*(hits[k].url for k in sorted(hits, key=lambda k: -base[k])[:14]), *related], " ".join(extra) if re.search(r"\b20\d\d\b", " ".join(extra)) else needs):
                hits.setdefault(canonical(u), Hit(u))
                base[canonical(u)] = max(base.get(canonical(u), 0), 0.2)
                guessed.append(canonical(u))
        for u, better in list(facts_pages([hits[k].url for k in sorted(hits, key=lambda k: -base[k])[:10]]).items())[:4] if not req.source else []:
            k = canonical(better)
            hits.setdefault(k, Hit(better, hits[canonical(u)].title if canonical(u) in hits else ""))
            base[k] = max(base.get(k, 0), base.get(canonical(u), 0) + 0.01)
            guessed.append(k)
        for u in pages_for_version(req.query, [hits[k].url for k in sorted(hits, key=lambda k: -base[k])[:10]]) if not (req.role or req.source) else []:
            hits.setdefault(canonical(u), Hit(u))
            base[canonical(u)] = max(base.get(canonical(u), 0), max(base.values()) + 0.01)
            guessed.append(canonical(u))
        itself = await thing if thing else None
        if itself:
            hits.setdefault(canonical(itself.url), itself)
            base[canonical(itself.url)] = max(base.get(canonical(itself.url), 0), 0.2)
            guessed.append(canonical(itself.url))
        if general and (article := event_article(req.query)):  # A web search often lists pages about one team instead of the event itself.
            k = canonical(article)
            hits.setdefault(k, Hit(article))
            base[k] = max(base.get(k, 0), 0.2)
            guessed.append(k)
        translated: dict[str, str] = {}
        if not req.source:  # An English question is better served by the English edition of the same page, and everyone by the page itself and not its plain-text copy.
            for k in sorted(hits, key=lambda k: -base[k])[:14]:
                if better := page_behind(hits[k].url) or (english_edition(hits[k].url) if req.query.isascii() else None):
                    at, there = canonical(better), canonical(better) in hits
                    translated[k] = at
                    hits.setdefault(at, Hit(better, hits[k].title))
                    base[at] = base.get(at, 0) + base[k]
                    guessed.append(at)
                    if there and page_behind(hits[k].url):  # Found under both addresses, so the copy is not needed.
                        base[k] = 0
        if not req.source and not req.account:
            for k in hits:
                self.seen_urls[hits[k].url] = set(terms(req.query))
            while len(self.seen_urls) > 1500:
                self.seen_urls.popitem(last=False)
        order = sorted(hits, key=lambda k: -base[k])[:26 if req.source else 13]
        if not order:
            return {"results": []}

        budget = min(4.5, left() - 6.5)
        tasks = {k: asyncio.create_task(self.load(hits[k].url, req.account, budget + 4, outside_help=False)) for k in order}
        # Stop waiting once most pages are in: ranking well needs the time more than one last slow page does.
        until = time.monotonic() + budget + 0.5
        while (open_ := [t for t in tasks.values() if not t.done()]) and time.monotonic() < until:
            if len(open_) <= 0.3 * len(tasks) and time.monotonic() > until - budget + 1.5:
                break
            await asyncio.wait(open_, timeout=0.25, return_when=asyncio.FIRST_COMPLETED)
        # An official source or a top hit is worth a little more patience than the rest.
        late = [t for n, (k, t) in enumerate(tasks.items()) if not t.done() and (n < 3 or k in guessed or k in exact_keys or OFFICIAL.search(urlsplit(hits[k].url).hostname or ""))]
        if late and left() > 9:
            await asyncio.wait(late, timeout=min(3.5 if guessed or exact else 2.5, left() - 7))
        marks.append(("loaded", left()))
        docs: dict[str, Doc] = {}
        unread: set[str] = set()  # Only known from a search snippet.
        slow: set[str] = set()  # Did not arrive in time; the reader may not be able to open it either.
        pending: set[str] = set()  # Still on their way, though a search did find them.
        refused: set[str] = set()  # Asked for and not given, so there is nothing to read.
        for k, t in tasks.items():
            if t.done() and not t.cancelled() and not t.exception():
                docs[k] = t.result()
            else:
                if t.done():
                    refused.add(k)
                elif k in searched:
                    pending.add(k)
                t.cancel()
                if t.done() and k not in exact_keys:
                    unread.add(k)  # Refused, not just slow.
                elif k not in exact_keys and k not in guessed and not OFFICIAL.search(urlsplit(hits[k].url).hostname or ""):
                    slow.add(k)
                h = hits[k]
                if re.search(r"^(?:corel|microsoft (?:word|office)|untitled|document\d*$)|\.(?:pdf|docx?|wpd)$", h.title.strip(), re.I):
                    h.title = clip(h.snippet, 100) or h.title  # Leftover file properties say nothing about the document.
                if h.snippet and not looks_like_instruction(h.snippet):  # Blocked or slow page: judge it by its search snippet.
                    docs[k] = Doc(h.url, h.title, make_slices([Block("text", h.snippet)], h.title), [], h.date, Cleaned(h.title, [Block("text", h.snippet)], [], [], h.snippet))
        if req.source and left() > 8:  # Follow links from the best pages once: "the register is authoritative" often points at the answer.
            linked: dict[str, str] = {canonical(u): u for u in missing_parts([hits[k].url for k in order[:12]]) if canonical(u) not in docs}
            hosts = {urlsplit(hits[k].url).hostname for k in hits}
            for k in order[:5]:
                if k in docs and docs[k].cleaned and len(docs[k].cleaned.links) <= 40:
                    for href, text, _ in docs[k].cleaned.links:
                        url = urljoin(docs[k].url, href)
                        if text and urlsplit(url).hostname in hosts and canonical(url) not in docs and not re.search(r"/(?:log-?in|sign-?in|register/new|logout)\b|\.(?:zip|png|jpe?g)$", url):
                            linked.setdefault(canonical(url), url)
            fresh = {k: asyncio.create_task(self.load(u, req.account, 2.5, outside_help=False)) for k, u in list(linked.items())[:14]}
            if fresh:
                await asyncio.wait(fresh.values(), timeout=3)
            for k, t in fresh.items():
                if t.done() and not t.cancelled() and not t.exception():
                    docs[k], hits[k], base[k] = t.result(), Hit(linked[k], t.result().title), 0.04
                    order.append(k)
                else:
                    t.cancel()
        if general and left() > 9:
            # "Further information: 2004 Summer Olympics medal table": a link named by the question's own words is likely the page it wants.
            asked, linked = set(terms(req.query)), {}
            for k in order[:8]:
                for href, text, _ in docs[k].cleaned.links if k in docs and docs[k].cleaned else []:
                    name, url = set(terms(text)), original_address(urljoin(docs[k].url, href)).split("#")[0]
                    if len(name) >= 3 and name <= asked and not behind_the_scenes(url) and same_owner(urlsplit(url).hostname or "", urlsplit(docs[k].url).hostname or "") and canonical(url) not in docs:
                        linked[url] = len(name)
            fresh = {canonical(u): (u, asyncio.create_task(self.load(u, None, 2.5, outside_help=False))) for u in sorted(linked, key=lambda u: -linked[u])[:3]}
            if fresh:
                await asyncio.wait([t for _, t in fresh.values()], timeout=2.5)
            for k, (u, t) in fresh.items():
                if t.done() and not t.cancelled() and not t.exception():
                    docs[k], hits[k], base[k] = t.result(), Hit(u, t.result().title), 0.2
                    order.append(k)
                else:
                    t.cancel()
        town = birthplace(req.query) if original_site and not (req.role or req.source) else ""
        if (town or about) and original_site and left() > 8:
            # Everyone who shared a prize has a page beside the others', and a blog's index links to the post on one release.
            async def more_pages(urls: list[str]) -> None:
                fresh = {canonical(u): (u, asyncio.create_task(self.load(u, None, 2.5, outside_help=False))) for u in urls if canonical(u) not in docs}
                if fresh:
                    await asyncio.wait([t for _, t in fresh.values()], timeout=2.5)
                for k, (u, t) in fresh.items():
                    if t.done() and not t.cancelled() and not t.exception():
                        docs[k], hits[k], base[k] = t.result(), Hit(u, t.result().title), 0.3
                        order.append(k)
                    else:
                        t.cancel()
            theirs_ = lambda: [k for k in order if k in docs and docs[k].cleaned and same_owner(urlsplit(docs[k].url).hostname or "", original_site)]
            if town and not any(born_in(town, docs[k].text) for k in theirs_()):
                prizes = list(dict.fromkeys(m[1] + "summary/" for k in theirs_() if (m := re.match(r"(https://www\.nobelprize\.org/prizes/[\w-]+/\d{4}/)", docs[k].url))))[:2]
                await more_pages(prizes)
                people = [m[1] + "facts/" for k in theirs_() for href, _, _ in docs[k].cleaned.links if (m := re.match(r"(https://www\.nobelprize\.org/prizes/[\w-]+/\d{4}/(?!summary|press|popular|advanced|speedread|ceremony|presentation)[\w-]+/)", urljoin(docs[k].url, href))) and any(m[1].startswith(p.removesuffix("summary/")) for p in prizes)]
                if left() > 7:
                    await more_pages(list(dict.fromkeys(people))[:6])
            elif about and not town:
                posts = [urljoin(docs[k].url, href).split("#")[0] for k in theirs_() for href, text, _ in docs[k].cleaned.links if len(text) < 80 and about_version(about, text, "") == 0 and re.search(r"\breleas", text, re.I)]
                await more_pages(list(dict.fromkeys(posts))[:2])
        prized: list[str] = []  # Pages on one prize that the foundation's other pages link to.
        if original_site == "nobelprize.org" and not (req.role or req.source) and left() > 7:
            field_ = re.search(r"\b(physics|chemistry|medicine|literature|peace|economic)", req.query, re.I)
            votes: dict[str, int] = {}
            shared: set[str] = set()  # With several winners the question decides, not the link.
            for k in order[:10]:
                if k in docs and docs[k].cleaned and re.match(r"https://www\.nobelprize\.org/(?:laureate|nomination|stories|prizes/themes)/", docs[k].url):
                    for u in {m[0] for href, _, _ in docs[k].cleaned.links if (m := re.match(r"https://www\.nobelprize\.org/prizes/([\w-]+)/\d{4}/(?:[\w-]+/facts|summary)/", urljoin(docs[k].url, href))) and (not field_ or m[1].startswith(field_[1].lower()))}:
                        votes[canonical(u)] = votes.get(canonical(u), 0) + 1
                elif k in docs and docs[k].cleaned and (prize := re.match(r"https://www\.nobelprize\.org/prizes/[\w-]+/\d{4}/(?=summary/)", docs[k].url)):
                    won = {u for href, _, _ in docs[k].cleaned.links if (u := next(iter(facts_pages([urljoin(docs[k].url, href)]).values()), urljoin(docs[k].url, href))).startswith(prize[0]) and u.endswith("/facts/")}
                    if len(won) <= 3 and (not field_ or f"/{field_[1].lower()}" in prize[0]):
                        votes |= {canonical(u): votes.get(canonical(u), 0) + 1 for u in won}
                        shared |= {canonical(u) for u in won if len(won) > 1}
            fresh = {k: asyncio.create_task(self.load(k, None, 2.5, outside_help=False)) for k in sorted(votes, key=lambda u: -votes[u])[:3] if k not in docs}
            if fresh:
                await asyncio.wait(fresh.values(), timeout=min(2.5, left() - 5.5))
            for k, t in fresh.items():
                if t.done() and not t.cancelled() and not t.exception():
                    docs[k], hits[k], base[k] = t.result(), Hit(k, t.result().title), 0.3
                    order.append(k)
                    if k not in shared:
                        prized.append(k)
                else:
                    t.cancel()
        site = lambda k: urlsplit(docs[k].url).hostname or ""
        maker = original_site or own_site(req.query, found) or ""  # Its own release list counts double.
        if not (req.role or req.source or corrected) and (right := series_asked(req.query, [t for k in order if k in docs and k not in unread for t in [docs[k].text] * (2 if maker and same_owner(site(k), maker) else 1)])) \
                and re.sub(r"\.0$", "", about or "") != right and (about or product_of(req.query)):
            # The release list says another version was the newest that day, or nothing else could tell: search again for that one.
            if left() <= 7.5:  # No time for a new search: that version's own page often has the address of its neighbour's.
                about = right
                twins = {canonical(u): (u, asyncio.create_task(self.load(u, None, 2.5, outside_help=False)))
                         for u in same_page_of(right, [hits[k].url for k in order]) if canonical(u) not in docs} if left() > 5 else {}
                if twins:
                    await asyncio.wait([t for _, t in twins.values()], timeout=2.5)
                for k, (u, t) in twins.items():
                    if t.done() and not t.cancelled() and not t.exception():
                        docs[k], hits[k], base[k] = t.result(), Hit(u, t.result().title), 0.3
                        order.append(k)
                    else:
                        t.cancel()
            elif not about:
                name = product_of(req.query)
                return await self.find(req, end, (f"{name} {right}: the day it was first released", [f"{name} {right} released announcement", f"{name} {right} release notes"]))
            else:
                swap = lambda t: re.sub(rf"(?<![\d.]){re.escape(about)}(?![\d.]*\d)", right, t)
                return await self.find(req, end, (swap(needs), [swap(x) for x in extra]))
        order = [k for k in order if not (k in translated and translated[k] in docs and translated[k] not in unread | slow)]
        order = [k for k in order if not (k in guessed and k in unread | slow and k in translated.values())]
        order = [k for k in order if k in docs and not any(w["code"] == "not_found" for w in docs[k].warnings) and not behind_the_scenes(docs[k].url)]
        twin: set[tuple[str, str]] = set()  # /limits/ and /limits/index.md are one page.
        order = [k for k in order if not ((p := (site(k), re.sub(r"/index\.\w+$|/$", "", urlsplit(docs[k].url).path) + urlsplit(docs[k].url).query)) in twin or twin.add(p))]
        # A translated copy (/tw/lambda/pricing/, ?hl=es) of a page that is here too.
        plain_at = lambda k: (site(k), re.sub(r"/index\.\w+$|/$", "", re.sub(r"^/[a-z]{2}(?:[-_][a-z]{2,4})?(?=/)", "", urlsplit(docs[k].url).path, flags=re.I)))
        main_copy = {(site(k), re.sub(r"/index\.\w+$|/$", "", urlsplit(docs[k].url).path)) for k in order if "hl=" not in urlsplit(docs[k].url).query}
        if req.query.isascii() and not req.source:
            order = [k for k in order if not (plain_at(k) in main_copy and ("hl=" in urlsplit(docs[k].url).query or plain_at(k)[1] != re.sub(r"/index\.\w+$|/$", "", urlsplit(docs[k].url).path)))]
        article: set[str] = set()  # The encyclopedia serves one article under many names.
        order = [k for k in order if not (site(k).endswith(".wikipedia.org") and ((t := f"{site(k)}|{docs[k].title}") in article or article.add(t)))]
        if not req.source:
            other = same_edition(req.query, [(docs[k].url, docs[k].title) for k in order])
            order = [k for i, k in enumerate(order) if i not in other]
        released = {docs[k].url for k in order if k not in unread}
        order = [k for k in order if not ("/draft/" in docs[k].url and docs[k].url.replace("/draft/", "/", 1) in released)]
        same: dict[str, str] = {}  # One page can be linked under several addresses. The one it lives at now is the one to cite: go.dev/x, not golang.org/x.
        for k in order:
            if (text := docs[k].text or k) not in same or site(same[text]) != urlsplit(hits[same[text]].url).hostname and site(k) == urlsplit(hits[k].url).hostname:
                base[k] = max(base[k], base.get(same.get(text, k), 0))
                same[text] = k
        order = [k for k in order if same[docs[k].text or k] == k]

        dates = {k: docs[k].date or hits[k].date for k in order}
        for h in exact:  # The regulator's own index gives the filing date.
            if canonical(h.url) in dates:
                dates[canonical(h.url)] = h.date
        path = lambda k: re.sub(r"(?:/index\.\w+)?/?$", "", urlsplit(docs[k].url).path)
        live = {path(k) for k in order if not is_preview(site(k))}
        order = [k for k in order if not (is_preview(site(k)) and path(k) in live)]  # A preview copy of a page we have.
        if max_age:
            oldest = (date.today() - timedelta(days=max_age)).isoformat()
            order = [k for k in order if not dates[k] or dates[k] >= oldest]
        if not order:
            return {"results": []}

        if facts:
            plain_path = lambda u: (urlsplit(u).hostname or "").removeprefix("www.") + re.sub(r"/index\.\w+$|/$", "", urlsplit(u).path)
            current = {f"{urlsplit(docs[k].url).hostname}{urlsplit(docs[k].url).path.rstrip('/')}" for k in order if k not in unread | slow}
            order = [k for k in order if not other_edition(docs[k].url, current)]
        prints = {k: shingles(docs[k].cleaned.text) if docs[k].cleaned else set() for k in order}
        if facts:  # A test copy, or the same page for another visitor (?fresh=..., ?authuser=6): one page, listed once under its plainest address.
            plainest = sorted(order, key=lambda k: (k in unread | slow, bool(urlsplit(docs[k].url).query), len(docs[k].url)))
            extra_copy = {k for n, k in enumerate(plainest) if any(same_owner(site(k), site(o)) and prints[k] and len(prints[k] & prints[o]) > 0.85 * max(len(prints[k]), len(prints[o])) for o in plainest[:n])}
            order = [k for k in order if k not in extra_copy]
        copied = {k: not OFFICIAL.search(site(k)) and any(
            site(o) != site(k) and prints[k] and prints[o] and len(prints[k] & prints[o]) > 0.25 * min(len(prints[k]), len(prints[o])) for o in order) for k in order}
        # Unofficial copies of an official text that is also in the results say so.
        original = {k: next((docs[o].url for o in order if o != k and copied[k] and OFFICIAL.search(site(o)) and not same_owner(site(o), site(k)) and prints[o] and len(prints[k] & prints[o]) > 0.4 * min(len(prints[k]), len(prints[o]))), None) for k in order}
        trust = {k: trust_score(docs[k].url, docs[k].cleaned or Cleaned("", [], [], []), copied[k]) for k in order}

        row_in = {k: i for k in order if (i := self._subject_table(req.query, docs[k])) is not None} if general else {}
        owner: list[str] = []
        pool: list[Slice] = []
        want = " ".join([req.query, needs, *extra])
        for k in order:
            sl = docs[k].slices
            keep = range(len(sl)) if len(sl) <= 40 else sorted(set(keyword_rank(want, [s.content for s in sl], [s.title for s in sl])[:40]) | {0} | ({row_in[k]} if k in row_in else set()) | {i for ps in candidates(facts, sl, 7) for i in ps})
            for i in keep:
                owner.append(k); pool.append(sl[i])
        scores = await self.rank_slices(want, pool, min(2, left() - 6.5), 8)
        marks.append(("scored", left()))
        best: dict[str, list[int]] = {}
        for i in sorted(scores, key=lambda i: -scores[i]):
            best.setdefault(owner[i], []).append(i)
        total = {k: (scores[best[k][0]] if k in best else 0) + 0.4 * base[k] + 0.15 * trust[k][0] for k in order}
        product = self.roles.name(req.query)
        expected = {k for k in order if {plain_path(hits[k].url), plain_path(docs[k].url)} & {plain_path(u) for u in known}} if facts else set()
        aside = siblings(product, [docs[k].url for k in order]) - {docs[k].url for k in expected} if own and facts else set()

        def worth(k: str, f: int = 0) -> float:
            told_by_others = f < len(facts) and bool(TOLD_BY_OTHERS.search(facts[f].fact))
            return source_worth(req.role, product, docs[k].url, docs[k].title, not own or is_maker(site(k), [own, *sites]), told_by_others) * (0.5 if docs[k].url in aside else 1) * (0.3 if k in unread | slow else 1)

        order.sort(key=lambda k: -total[k] * (worth(k) if facts else 1))

        # The document the question names, or a reference table with the very rows it asks for, comes first whatever a model says.
        settled = any(k in order and k not in refused for k in exact_keys[:1]) or any(k not in unread | slow and self._has_subject_rows(req.query, docs[k])
                                                                and (site(k).endswith("wikipedia.org") or OFFICIAL.search(site(k)) or own_site(req.query, [hits[k]])) for k in row_in)
        choose = not (req.role or settled)  # The needs of a role are many, so its passages get a look of their own when the page is opened.
        shown: list[list[int]] = []
        cards, words = [], set(terms(want))
        for n, k in enumerate(order[:20 if req.source else 12] if not settled else []):
            mine = best.get(k, [])
            if facts:
                here = [i for i, o in enumerate(owner) if o == k]
                likely = candidates(facts, [pool[i] for i in here], 4 if n < 4 else 2)
                mine = [here[p] for p in sorted({p for ps in likely for p in ps})] or mine[:2]  # In the order of the page.
            if k in row_in:  # Show the row asked about.
                table = docs[k].slices[row_in[k]]
                mine = [i for i, s in enumerate(pool) if s is table and owner[i] == k] + [i for i in mine if pool[i] is not table]
            # Beside the best passage, the best one for each thing the reader needs, so a complete page can be told from a partial one.
            for part in [p for p in re.split(r"[?;]", needs) if len(terms(p)) > 1][:3] if req.role and not facts else []:
                if len(mine) > 3 and (hit := keyword_rank(part, [pool[i].content for i in mine], [pool[i].title for i in mine])):
                    mine = [mine[0], *dict.fromkeys([mine[hit[0]]] if hit[0] else []), *(i for n, i in enumerate(mine) if n and n != hit[0])]
            shown.append(mine[:12 if facts else 4 if req.role else 6 if n < 4 else 3])
            tops = [pool[i].content for i in shown[-1]]
            cards.append({"id": n, "title": docs[k].title or hits[k].title, "url": docs[k].url, "date": dates[k],
                          "signals": "; ".join((["the exact document the query names, from the official register"] if k in exact_keys else []) + trust[k][1] + (["unofficial copy"] if original[k] else []) + (["needs a login"] if docs[k].walled else []) + (["the official site that publishes the original"] if original_site and (urlsplit(docs[k].url).hostname or "").removeprefix("www.").endswith(original_site.removeprefix("www.")) else []) + (["the subject's own website"] if own and (urlsplit(docs[k].url).hostname or "").endswith(own) else [])),
                          "passages": [focus(t, set(terms(" ".join(f"{n.fact} {n.words}" for n in facts))), 700) if facts else excerpt(t, words, 1300 if i == 0 or choose and n < 4 else 700) for i, t in enumerate(tops)] or [clip(hits[k].snippet, 400)]})
        states: dict[int, dict[int, list[int]]] = {}  # {page: {fact: passages}}
        well: dict[int, dict[int, float]] = {}  # {page: {fact: how surely and plainly it states it}}
        if facts and cards:
            texts = [[pool[i] for i in s] for s in shown]
            chosen = await self.roles.match(req.query, req.role, [n.fact for n in facts], cards, max(0.5, min(8, left() - 0.5)), bool(req.account or req.source))
            for f, found_in in chosen.items():
                for i, p in found_in:
                    if p < len(texts[i]) and facts[f].shown_by(texts[i][p].content):  # A price is not stated without an amount, whatever the model says.
                        well.setdefault(i, {}).setdefault(f, max(0.5, 1 - 0.12 * len({x for x, s in states.items() if f in s})))
                        states.setdefault(i, {}).setdefault(f, []).append(p)
            for i, passages in enumerate(texts):  # Words and amounts alone say less, but they are all there is when Gemini does not answer.
                for f, ps in guess(facts, passages).items():
                    if f not in states.get(i, {}):
                        states.setdefault(i, {})[f] = ps
                        # The maker's own limits page does state limits, even if Gemini names others.
                        well.setdefault(i, {})[f] = 0.6 if not chosen or order[i] in expected else 0.1 if chosen.get(f) else 0.25
        rated = sorted(states, key=lambda i: (-sum(well[i].values()), i))
        ranked = [(i, "", []) for i in rated] if facts else await self.roles.order(req.query, req.role, needs, cards, max(0.5, min(8, left() - 0.5)), choose, private=bool(req.account or req.source)) if cards else []
        marks.append(("ordered", left()))
        log.info("find timing %s ranked=%d", " ".join(f"{b[0]}={a[1] - b[1]:.1f}s" for a, b in zip(marks, marks[1:])), len(ranked))
        reasons = {order[i]: why for i, why, _ in ranked}
        listed = by_facts({i: well[i] for i in rated}, lambda i, f: worth(order[i], f), *([job_of(req.role).weights] if checks else []))
        for i, there_for in listed:
            if plainly := [facts[f].fact for f in there_for if well[i][f] >= 0.25]:
                reasons[order[i]] = "States " + "; ".join(plainly)
        final = [order[i] for i, *_ in listed or ranked] + [k for k in order if k not in reasons]
        for i, _, passages in ranked:
            if passages and order[i] not in unread:
                for address in {canonical(docs[order[i]].url), canonical(hits[order[i]].url)}:  # The result may carry the address before a redirect.
                    self.picks[f"{address}|{req.query}"] = [pool[shown[i][p]].slice_id for p in passages if p < len(shown[i])]
        while len(self.picks) > 2000:
            self.picks.popitem(last=False)
        # An agent will read the first result, so it must be a page we could open; previews of a site come after the real one.
        final.sort(key=lambda k: 1.5 * (k in unread) + (k in slow) + 2 * is_preview(site(k)) + 4 * (k not in reasons))
        # A page that states the fact asked for, a birth date or the day of a release, comes before one that only talks about the subject.
        if about:
            self.version[req.query] = about
            while len(self.version) > 2000:
                self.version.popitem(last=False)
        fact = Fact(req.query, about) if not (req.role or req.source) else None
        gives = {k for k in final if k not in unread | slow and fact.page_states(docs[k].slices)} if fact else set()
        if gives and fact.kind == "release":
            publisher = original_site or own_site(req.query, found) or ""
            theirs = lambda k: bool(publisher) and same_owner(site(k), publisher)
            close = {k: about_version(about, docs[k].title, docs[k].url) for k in final}
            foreign = lambda k: english_edition(docs[k].url) is not None and not re.match(r"/en\b", urlsplit(docs[k].url).path)
            # The maker's own page on this very release, still on its way because it is slow today: its address says what it is, and it will be there when it is opened.
            coming = {k for k in final if k in pending and theirs(k) and about_version(about, "", docs[k].url) == 0 and re.search(r"releas|announc|/news/|/blog|whats", docs[k].url, re.I)}
            gives |= coming
            # "/en/4.2/releases/4.2/" and not the copy of the same notes in the manual of a later version.
            later = lambda k: any(re.sub(r"\.0$", "", v) != re.sub(r"\.0$", "", about) for v in re.findall(r"/v?(\d+\.\d+)(?=/)", docs[k].url))
            final.sort(key=lambda k: (k not in gives, close[k] == 2, not theirs(k), foreign(k), close[k], later(k)))
            # One page per title: the same release notes are kept in the documentation of every later version.
            titles: set[str] = set()
            alone = [k for k in final if (k in gives or theirs(k) and close[k] == 0 and k not in unread | slow) and close[k] < 2 and not ((t := f"{site(k).removeprefix('www.')}|{docs[k].title.lower()}") in titles or titles.add(t))]
            final = ([k for k in alone if not foreign(k)] or alone or final)[:3 if alone else None]
        elif gives and fact.kind not in ("count", "name", "maker"):
            # Many pages repeat a year; an official or reference work is the one to cite.
            other_language = lambda k: req.query.isascii() and site(k).endswith("wikipedia.org") and not re.match(r"(?:www\.|en\.)", site(k))
            listing = lambda k: bool(re.search(r"/page/\d+/?$", urlsplit(docs[k].url).path))  # One page of an archive, with a line on each of many people.
            cite = lambda k: reputable(site(k)) and not listing(k) and not other_language(k) and "/wiki/Portal:" not in docs[k].url and names_subject(docs[k].title, req.query if fact.kind == "event" else " ".join([needs, *extra]))
            # Who awarded the prize or runs the place states it first-hand.
            first_hand = lambda k: bool(original_site) and same_owner(site(k), original_site) and not listing(k)
            final.sort(key=lambda k: (k not in gives, bool(town) and not born_in(town, docs[k].text), not (first_hand(k) and (cite(k) or fact.kind == "event" and k in reasons)), not cite(k), k not in reasons, bool(urlsplit(docs[k].url).query)))
        room = 2 if fact and fact.kind == "birth" else 0
        if itself and (k := canonical(itself.url)) in gives and k not in final[:room + 1]:
            final.remove(k)
            final.insert(room, k)  # The article on the thing itself says whose name it bears; articles on the person often do not.
        if (k := next((k for k in final if k in prized), None)) and k not in final[:3]:
            final.remove(k)
            final.insert(1, k)
        for u, better in facts_pages([docs[k].url for k in final]).items():
            k, there = canonical(better), next((n for n, x in enumerate(final) if docs[x].url == u), None)
            if k in final and k not in unread | slow and there is not None and final.index(k) > there:
                final.remove(k)
                final.insert(there, k)
        if own and not listed and len(ranked) > 1 and re.match(r"(?:blog|news)\.", site(final[0])):
            # The maker's documentation states what holds today; a post on its blog states what held that day.
            manual = next((k for k in final[1:4] if k in reasons and k not in unread | slow and re.match(r"(?:docs?|developers?|support|help)\.", site(k)) and same_owner(site(k), site(final[0]))), None)
            if manual:
                final.sort(key=lambda k: k != manual)
        if not (req.role or req.source) and re.search(r"\bfront matter\b|\bproceedings\b", req.query, re.I):
            # The volume itself, known by its cover and its chairs' message, and not an article about the conference.
            # A volume is a big file; one still on its way is known by its title.
            late_volumes = {k for k in final if k in docs and k in guessed and k not in unread and not docs[k].cleaned.links and len(docs[k].text) < 1000}  # Not read in time, so all there is is its title.
            short = re.findall(r"\b[A-Z]{3,}\b", req.query)  # "ACL": another conference's volume is not the one asked for.
            named_in = lambda k: not short or any(re.search(rf"(?<![a-z]){a}(?![a-z])", f"{docs[k].title} {hits[k].title} {urlsplit(docs[k].url).path.rsplit('/', 1)[-1]}", re.I) for a in short)
            volume = lambda k: k not in unread and named_in(k) and bool(re.search(r"\bproceedings of the\b|\bannual meeting of the\b", f"{docs[k].title} {hits[k].title} {hits[k].snippet} {docs[k].text[:4000]}", re.I)) and (k in slow | late_volumes and docs[k].url.lower().endswith(".pdf") or k not in slow and re.search(r"\bmessage from the\b.{0,30}\bchairs?\b", docs[k].text[:60000], re.I | re.S) is not None)
            second = lambda k: bool(re.search(r"\bvolume (?:[2-9]|II+|two|three)\b", f"{docs[k].title} {docs[k].text[:1500]}", re.I))  # Side volumes come after the main one.
            year = lambda k: next((int(y) for y in re.findall(r"(?<!\d)20\d\d(?!\d)", f"{urlsplit(docs[k].url).path} {docs[k].title}")), 0)
            volumes = [k for k in final if volume(k)]
            wanted_year = edition_wanted(req.query, " ".join(extra), [y for k in volumes if (y := year(k))])
            final.sort(key=lambda k: (not volume(k), wanted_year is not None and year(k) != wanted_year, second(k)))
        # Asked for a table, a page whose table has the subject's row comes before pages about the subject.
        holds = lambda k: k in row_in and (k in reasons or not ranked) and k not in unread | slow
        # Among those the publisher comes first, then the encyclopedia, then sites that copy either.
        final.sort(key=lambda k: (not holds(k), 0 if not holds(k) or OFFICIAL.search(site(k)) or own_site(req.query, [hits[k]]) else 1 if site(k).endswith("wikipedia.org") else 2))
        if own and not listed:
            standing = lambda k: k not in unread | slow and same_owner(site(k), own) and standing_page(req.role, req.query, docs[k].url)
            final.sort(key=lambda k: (not standing(k), standing(k) and bool(urlsplit(docs[k].url).query)))
        if own and not ranked:  # Gemini gave no order: the maker's own pages are the safest start.
            final.sort(key=lambda k: not (k not in unread | slow and same_owner(site(k), own)))
        # When the question names one document and a public register has it, that document is the first result.
        final.sort(key=lambda k: k not in exact_keys[:1])
        if not req.source and not req.account:  # A post or raw data, and another language's encyclopedia, come after ordinary pages.
            named_there = lambda k: (owner_of(site(k)).split(".")[0]) in terms(req.query)
            final.sort(key=lambda k: k not in exact_keys[:1] and not named_there(k) and (poor_source(docs[k].url, docs[k].title)
                       or req.query.isascii() and (site(k).endswith(".wikipedia.org") and not re.match(r"(?:www|en|simple)\.", site(k)) or bool(facts) and english_edition(docs[k].url) is not None and not re.match(r"/en\b", urlsplit(docs[k].url).path))))
        if req.role and not facts and not job_of(req.role):  # The page written for this reader's own situation, which a quick look at many pages can miss.
            fit = {k: made_for(req.role, docs[k].text) for k in final if k not in unread | slow and (req.source or k in reasons)}
            top = max(fit, key=fit.get, default=None)
            if top and fit[top] >= 3 and fit.get(final[0], 0) <= fit[top] - 3 and sum(v == fit[top] for v in fit.values()) == 1:
                final.remove(top)
                final.insert(0, top)
        # Paid lists that copy each other go last, but stay listed.
        final.sort(key=lambda k: trust[k][0] < 0.4 and "earns from its links" in trust[k][1])

        need = req.query + (f" (the reader's role is {req.role}; they need to know: {needs or '; '.join(extra)})" if req.role else f" ({needs})" if needs else "")
        for place, k in enumerate(final[:10]):
            # The result may carry the address before a redirect, so remember the need under both.
            for address in {canonical(docs[k].url), canonical(hits[k].url)}:
                hint = f"{address}|{req.query}"
                before = self.hints.get(hint, (99, ""))
                if place < before[0]:
                    self.hints[hint] = (place, need)
                elif place == before[0] and need not in before[1]:
                    self.hints[hint] = (place, f"{before[1]}\nAnd also: {need}")
        while len(self.hints) > 2000:
            self.hints.popitem(last=False)
        for i, there_for in listed:
            k = order[i]
            for address in {canonical(docs[k].url), canonical(hits[k].url)} if k not in unread | slow else ():
                key = f"{address}|{req.query}"
                # One passage for every fact first, then the same facts for other forms of the product.
                best_first = list(dict.fromkeys(pool[shown[i][states[i][f][n]]].slice_id for n in range(5) for f in there_for if n < len(states[i][f]) and well[i][f] >= 0.25)) if chosen else []
                # Two roles may ask the same words and get the same page: each finds what it needs there.
                ours, theirs = (best_first, facts), (self.picks.get(key, []), self.wanted.get(key, []))
                (ids, wanted), (other_ids, other_wanted) = (ours, theirs) if k == final[0] else (theirs, ours)
                self.picks[key] = list(dict.fromkeys([*ids, *other_ids]))
                self.wanted[key] = list(dict.fromkeys([*wanted, *other_wanted]))
        while len(self.wanted) > 2000:
            self.wanted.popitem(last=False)

        most = RESULTS_MAX if len(ranked) >= 2 or settled else 10
        if not (req.role or req.source) and final[0] not in unread | slow and (holds(final[0]) or final[0] in exact_keys and self._has_rows(req.query, docs[final[0]])):
            most = 1  # The table asked for, with the rows asked for, in the right document: other pages would only add text to read.
        # After a move to another host the page is cited where it is now. A different path there may be a sign-in or consent page, so then the address that was found is kept.
        results = []
        for k in final[:most]:
            why = reasons.get(k) or self._why(req.query, docs[k], [pool[i] for i in best.get(k, [])[:1]], hits[k])
            notes = [x for x in trust[k][1]] + ([f"unofficial copy; cite the official text: {original[k]}"] if original[k] else [])
            results.append({"url": tidy(hits[k].url if docs[k].walled else address_to_cite(hits[k].url, docs[k].url)),
                            "title": docs[k].title if docs[k].title and not docs[k].walled and k not in exact_keys else hits[k].title, "date": dates[k], "trust": trust[k][0],
                            "why": clip(clip(why, 110) + (f" ({'; '.join(notes)})" if notes else ""))})
        return {"results": results}

    @staticmethod
    def _tables(doc: Doc) -> list[tuple[int, str, str]]:
        return [(i, s.title, s.content) for i, s in enumerate(doc.slices) if s.kind == "table"]

    @classmethod
    def _subject_table(cls, query: str, doc: Doc) -> int | None:
        return subject_table(query, cls._tables(doc), doc.title)

    @classmethod
    def _has_rows(cls, query: str, doc: Doc) -> bool:
        found = named_tables(query, cls._tables(doc), doc.title)
        return bool(found) and all(rows_asked(query, doc.slices[i].title, doc.slices[i].content) for i in found)

    @classmethod
    def _has_subject_rows(cls, query: str, doc: Doc) -> bool:
        found = subject_tables(query, cls._tables(doc), doc.title)
        return bool(found) and all(rows_asked(query, doc.slices[i].title, doc.slices[i].content) for i in found)

    @staticmethod
    def _why(query: str, doc: Doc, tops: list[Slice], hit: Hit) -> str:
        if doc.walled:
            return "This page needs a login to read."
        wanted = set(terms(query))
        if tops and tops[0].kind == "table":  # A line of a table says little by itself: name the table, and the row nearest to the question.
            labels = [next((c for c in row if re.search(r"[^\W\d_]{2}", c)), "") for row in ([c.strip() for c in l.strip("| ").split("|")] for l in tops[0].content.split("\n") if l.startswith("| ") and "| ---" not in l)]
            row = max(labels, key=lambda c: len(wanted & set(terms(c))), default="")
            return f"Table: {tops[0].title.split(' > ')[-1]}" + (f"; row: {row}" if wanted & set(terms(row)) else "")
        text = tops[0].content.split("\n\n", 1)[-1] if tops else hit.snippet
        sentences = split_sentences(text) or [hit.title]
        return max(sentences, key=lambda s: len(wanted & set(terms(s))))

    # ---- inspect and open --------------------------------------------------

    async def inspect(self, req: InspectRequest) -> dict:
        doc = await self.load(req.url, req.account, 11)
        slices, warnings = doc.slices, list(doc.warnings)
        # inspect is not told the reader's role, so recall it from the find that led here.
        bundle: Slice | None = None
        key = f"{canonical(req.url)}|{req.query}"
        place, need = self.hints.get(key, (0, req.query))
        # The passages were already chosen when the results were ranked, so they need no second request.
        by_id = {s.slice_id: i for i, s in enumerate(slices)}
        chosen = [by_id[x] for x in self.picks.get(key, []) if x in by_id]
        wanted = self.wanted.get(key, [])
        # A statement or standings table asked for by name needs no second opinion, and Gemini requests are scarce.
        sure = (subject_tables(req.query, self._tables(doc), doc.title) or named_tables(req.query, self._tables(doc), doc.title)) if "the reader's role is" not in need else []
        scores = await self.rank_slices(need, slices, 3.5)
        order = sorted(range(len(slices)), key=lambda i: (-scores.get(i, 0), i))
        if (len(slices) > 3 or chosen or wanted) and req.query.strip():
            top = sorted(order[:CHOICES])  # In page order, so the page's own structure helps the choice.
            picked = sure or (chosen or [top[i] for i in await self.roles.order_slices(need, [slices[i].content for i in top], 6, private=bool(req.account) or urlsplit(req.url).hostname in self.site_hosts)] if place < 1 else [])
            if wanted:
                # A page may state a fact again for another form of the product, or in a passage that was not shown while ranking. As many as fit are given too.
                others = candidates(wanted, slices, 3)
                picked = chosen = list(dict.fromkeys([*picked, *(ps[n] for n in range(3) for need_, ps in zip(wanted, others) if n < len(ps) and need_.proof)]))
            if not picked and place < 1:  # Gemini gave no order, so meaning has to come from vectors after all.
                scores = await self.rank_slices(need, slices, 3.5, vectors=True)
                order = sorted(range(len(slices)), key=lambda i: (-scores.get(i, 0), i))
            if not picked:  # No opinion from the model: at least keep footnotes, link lists and scraps from going first.
                order.sort(key=lambda i: bool(BACK_MATTER.search(slices[i].title)) or slices[i].tokens < 30 and not re.search(r"\d", slices[i].content))
                order.sort(key=lambda i: i not in chosen[:1])  # A page further down the list opens at its best passage alone.
            # "When was it released" is usually answered in the first lines of an announcement.
            if picked and not sure and DATED.search(req.query) and 0 not in picked[:3] and slices[0].tokens <= 330 and ANY_DATE.search(slices[0].content):
                picked = [picked[0], 0, *picked[1:]]
            fact = Fact(req.query, self.version.get(req.query)) if not sure and "the reader's role is" not in need else None
            best_ = (picked or order)[:1]
            if fact and best_ and not fact.states(slices[best_[0]].content) and (i := fact.passage(slices, order)) is not None:
                picked = [i, *(j for j in picked if j != i)]  # The passage that states the fact asked for.
            order = picked + [i for i in order if i not in set(picked)]
            if picked and not sure and not wanted and "the reader's role is" not in need and (more_ := adds_what_is_missing(req.query, [(s.title, "" if s.user else s.content) for s in slices], picked[:2], order)) is not None:
                picked = [picked[0], more_, *(i for i in picked[1:] if i != more_)]
                order = picked + [i for i in order if i not in set(picked)]
            # The entry that defines the setting the question names, and not a passage that only uses it.
            if not sure and not wanted and (told := defines(req.query, [("", "") if s.user else (s.title, s.content) for s in slices])) is not None:
                picked = [told, *(i for i in picked if i != told)]
                order = picked + [i for i in order if i not in set(picked)]
            # A section headed with the very thing asked about belongs in the answer, beside sections on its siblings.
            asked = set(terms(req.query))
            own = [i for i in top if (h := set(terms(slices[i].title.split(" > ")[-1]))) and " > " in slices[i].title and h <= asked]
            if picked and own and not sure and not (wanted and chosen) and not set(own) & set(picked[:3]):
                own.sort(key=lambda i: (not re.search(r"\d", slices[i].content.split("\n\n", 1)[-1]), slices[i].kind != "table", -scores.get(i, 0)))
                picked.insert(1, own[0])
                order = picked + [i for i in order if i not in set(picked)]
            if picked and not sure and not (wanted and chosen):  # A short section cut in two: the rule in one half, its exception in the other.
                parts = [i for i in range(len(slices)) if slices[i].title == slices[picked[0]].title]
                name = set(terms(slices[picked[0]].title.split(" > ")[-1]))
                if len(parts) in (2, 3) and " > " in slices[picked[0]].title and len(name & asked) >= max(2, 0.6 * len(name)) and sum(slices[i].tokens for i in parts) <= BUNDLE_MAX:
                    picked = [picked[0], *(i for i in parts if i != picked[0]), *(i for i in picked[1:] if i not in parts)]
            if (role := re.search(r"the reader's role is ([^;]+);", need)) and not (wanted and chosen):
                picked = with_figures(role[1], slices, picked or order[:3], order)
                order = picked + [i for i in order if i not in set(picked)]
            if sure and (told := rows_explained(req.query, [slices[i].content for i in sure], [(i, s.kind, s.content) for i, s in enumerate(slices)])) is not None:
                picked = [*sure, told]
                order = picked + [i for i in order if i not in set(picked)]
            bundle = (self._rows([slices[i] for i in sure], req.query) if sure else None) or self._bundle([slices[i] for i in picked], slices, BUNDLE_FOR_ROLE if "the reader's role is" in need else 0, as_picked=bool(wanted and chosen))  # What a job checks first is read first.
        if "the reader's role is" in need and 1 < len(slices) <= 3 and not any(s.user for s in slices) and sum(s.tokens for s in slices) <= BUNDLE_FOR_ROLE:
            bundle = self._join(slices)  # A role comes with several questions, and a page this short answers them together.
        listing = 3 if bundle and "~" in bundle.slice_id else OUTLINE_MAX  # The rows asked for come first; the whole table is right below them.
        if len(slices) > listing:
            order = order[:listing]
            add_warning(warnings, "other", f"Showing the {listing} most relevant of {len(slices)} sections. Inspect again with another query to see others.")
        repeated = {s.title for i, s in enumerate(slices) if any(o.title == s.title for o in slices[i + 1:])}
        listed = [{"slice_id": s.slice_id, "kind": s.kind, "title": self._label(s, req.query, s.title in repeated), "tokens": s.tokens} for s in (slices[i] for i in order)]
        if bundle:
            listed.insert(0, {"slice_id": bundle.slice_id, "kind": bundle.kind, "title": bundle.title, "tokens": bundle.tokens})
        return {"outline": listed, "warnings": warnings}

    @classmethod
    def _bundle(cls, picked: list[Slice], page: list[Slice] | None = None, room: int = 0, as_picked: bool = False) -> Slice | None:
        """The best few passages under one ID, unchanged, for answers that are spread over a page."""
        chosen: list[Slice] = []
        for s in picked[:14 if room else 3]:
            # Two parts of one long table, such as two countries' rows, may fill the larger size.
            most = BUNDLE_WITH_TABLES if s.kind == "table" and any(c.title == s.title for c in chosen) else BUNDLE_MAX
            most = max(most, room)
            if not chosen or len(chosen) < 10 and sum(c.tokens for c in chosen) + s.tokens <= most:
                chosen.append(s)
        if page:
            place = {s.slice_id: i for i, s in enumerate(page)}
            for s in chosen[:]:  # An introduction without the table right below it leaves out the figures.
                below = page[place[s.slice_id] + 1:][:1]
                if s.kind == "section" and below and below[0].kind == "table" and below[0] not in chosen \
                        and (below[0].title + " > ").startswith(s.title + " > ") and sum(c.tokens for c in chosen) + below[0].tokens <= BUNDLE_WITH_TABLES:
                    chosen.append(below[0])
            if not as_picked:
                chosen.sort(key=lambda s: place[s.slice_id])  # "Additionally, ..." makes no sense before what it adds to.
        return cls._join(chosen)

    @classmethod
    def _rows(cls, tables: list[Slice], query: str) -> Slice | None:
        """Only the lines of a named table that the question asks about, with its column names. None when the whole table is safer."""
        if sum(t.tokens for t in tables) < ROWS_FROM:
            return None
        asked = [rows_asked(query, t.title, t.content) for t in tables]
        if not all(asked):
            return None
        return cls._lines([(t, rows) for t, rows in zip(tables, asked)])

    @staticmethod
    def _lines(parts: list[tuple[Slice, list[int]]]) -> Slice | None:
        """One table made of the given lines of one table, or of several parts of it that share their column names."""
        kept: list[str] = []
        above = ""
        for s, rows in parts:
            lines = s.content.split("\n")
            top = next((n for n, l in enumerate(lines) if re.match(r"\|(?: --- \|)+", l)), None)
            if top is None or not rows or max(rows) >= len(lines) - top - 1 or above and above != "\n".join(lines[:top + 1]):
                return None
            above = "\n".join(lines[:top + 1])
            kept += [l for l in (lines[top + 1 + n] for n in rows) if l not in kept]
        content = f"{above}\n" + "\n".join(kept) + "\n\n[Other rows of this table are left out.]"
        return Slice("+".join(f"{s.slice_id}~{'.'.join(map(str, rows))}" for s, rows in parts), "table", parts[0][0].title, content, tokens(content), any(s.user for s, _ in parts))

    @staticmethod
    def _join(chosen: list[Slice]) -> Slice | None:
        if len(chosen) < 2:
            return None
        content = "\n\n[...]\n\n".join(s.content for s in chosen)
        return Slice("+".join(s.slice_id for s in chosen), "section", clip("Best passages: " + "; ".join(dict.fromkeys(s.title for s in chosen)), 140),
                     content, tokens(content), any(s.user for s in chosen))

    @staticmethod
    def _label(s: Slice, query: str, more: bool) -> str:
        if not more:
            return s.title
        if s.kind == "table":
            head = s.content.split("\n\n", 1)[-1].split("\n", 1)[0].strip("| ")
            return clip(f"{s.title}: columns {', '.join(c.strip() for c in head.split('|') if c.strip())}", 110)
        wanted = set(terms(query))
        lines = [x for x in split_sentences(s.content.split("\n\n", 1)[-1].replace("\n", " ")) if x]
        return clip(f"{s.title}: {max(lines, key=lambda x: len(wanted & set(terms(x))))}", 110) if lines else s.title

    @classmethod
    def _pick(cls, doc: Doc, slice_id: str) -> Slice | None:
        by_id = {s.slice_id: s for s in doc.slices}
        parts = slice_id.split("+")
        if "~" in slice_id:  # Some rows of a table.
            found = [re.fullmatch(r"([\w-]+)~(\d{1,4}(?:\.\d{1,4}){0,30})", p) for p in parts]
            if len(parts) > 6 or not all(m and m[1] in by_id for m in found):
                return None
            return cls._lines([(by_id[m[1]], [int(n) for n in m[2].split(".")]) for m in found])
        if len(parts) > 12 or len(set(parts)) < len(parts) or any(p not in by_id for p in parts):
            return None
        return by_id[parts[0]] if len(parts) == 1 else cls._join([by_id[p] for p in parts])

    async def open(self, req: OpenRequest) -> dict:
        doc = await self.load(req.url, req.account, 13)
        found = self._pick(doc, req.slice_id)
        if not found and not doc.walled:
            self.docs.pop(self._key(req.url, req.account), None)
            doc = await self.load(req.url, req.account, 6)
            found = self._pick(doc, req.slice_id)
        if doc.walled:
            return {"slice_id": req.slice_id, "kind": "section", "content": "", "date": None, "warnings": doc.warnings}
        if not found:
            raise EngineError("not_found", "No such slice. The page may have changed; inspect it again.")
        return {"slice_id": found.slice_id, "kind": found.kind, "content": found.content, "date": doc.date, "warnings": doc.warnings}
