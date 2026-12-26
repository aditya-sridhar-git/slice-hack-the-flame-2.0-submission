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
from .fetch import Fetched, Fetcher
from .llm import Gemini, LLMUnavailable
from .rank import flat_table, keyword_rank, merge, named_tables, states_date_of, subject_rows, subject_table, terms, versions, vector_rank, whole_table
from .roles import Roles, subject, usual_for
from .caselaw import CaseLaw
from .court import court_opinion
from .filings import Filings, filing_title
from .search import PREVIEW, TEXT_MAX, english_edition, original_address, other_editions, own_site, missing_parts, same_owner, tidy, Hit, Tavily, canonical, parse_site_results, site_search_url
from .slice import Slice, excerpt, make_slices, tokens
from .trust import written_date, OFFICIAL, outdated_notice, page_date, shingles, trust_score

log = logging.getLogger("engine")
# Questions about something an organisation publishes, as opposed to a fact about a person or a building.
PUBLISHED = re.compile(r"\b(?:official|releas\w*|versions?|editions?|proceedings|notes|announce\w*|documents?|reports?|standards?|laws?|codes?|rules?|guid\w+|specifications?|changelog|filings?|minutes|papers?|polic\w+|manual)\b", re.I)
OUTLINE_MAX = 3  # Passages listed after the best one. The rest are one more inspect away.
RESULTS_MAX = 3  # An agent reads every result, so each extra one costs it text.
SITE_RESULTS_MAX = 5  # Within one site the pages are short.
BACK_MATTER = re.compile(r"(?:^|> )(?:references|notes|footnotes|external links|see also|further reading|bibliography|sources|citations|edit links|table of contents|- \S+)\b[^>]*$", re.I)
DATED = re.compile(r"\b(?:releas\w*|dates?|when|announc\w*|published|launch\w*|first|initial)\b", re.I)
ANY_DATE = re.compile(r"\b(?:19|20)\d\d-\d\d-\d\d\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (?:\d{1,2}(?:st|nd|rd|th)?,? )?(?:19|20)\d\d\b", re.I)
DOCUMENT = re.compile(r"\b(?:10-[KQ]|20-F|8-K|v\.|versus|RFC|PEP|proceedings|release notes?|changelog|API|docs?|documentation)\b", re.I)  # Questions about one kind of document, not general knowledge.
CASE = re.compile(r"\b[A-Z][\w.'&-]*\.? v\.? [A-Z]|\bIn re [A-Z]|\b\d+ (?:U\.S\.|F\.\dd|S\. ?Ct\.) \d+")
TICKET = re.compile(r"/(?:issues?|pull|commit|cl|bugs?|tickets?)/")  # Work in progress, even on the publisher's own site.
BY_PEOPLE = re.compile(r"\b(?:reddit|forums?|threads?|discussions?|opinions?|reviews?|experiences?|recommend\w*|people|users?)\b", re.I)
CHOICES_LONG = 40  # In a court opinion the deciding sentence rarely repeats the words of the question.
CHOICES = 18  # Passages Gemini chooses from when a page is inspected.
BUNDLE_MAX, BUNDLE_WITH_TABLES = 700, 900  # tokens
OPINION_MAX = 1000  # Three full paragraphs of a court opinion.
FIND_SECONDS = 16.5
INSPECT_SECONDS = 17.5  # The benchmark allows 20.
STALL_SECONDS = 4  # Some sites stop halfway through a download; a second try then usually works at once.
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


def is_answer_key(text: str) -> bool:
    """A question-and-answer test set, such as a benchmark's data file or a report of how a model did on it."""
    return len(re.findall(r"[\"']question[\"']\s*:", text[:400_000], re.I)) >= 3 and len(re.findall(r"[\"'](?:gold_?|expected_?|correct_?)?answers?[\"']\s*:", text[:400_000], re.I)) >= 3 \
        or len(re.findall(r"\b(?:expected|gold|reference|ground[- ]truth) answer\b", text[:400_000], re.I)) >= 3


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
            name = "Table"
            if len(rows) > 2 and rows[0][0] and not any(rows[0][1:]) and sum(map(bool, rows[1])) > 1:  # The table's own name fills its first row.
                name = re.sub(r"\s*\\?\[\w+\\?\]$", "", rows.pop(0)[0])
            blocks.append(Block("table", name, rows=list(rows)))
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
    doc = Doc(page.url, clip(cleaned.title, 200), make_slices(cleaned.blocks, cleaned.title), list(cleaned.warnings), when, cleaned)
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
        self.indexes = [Filings(fetcher), CaseLaw(fetcher)]  # Public registers that find a named document directly.
        self.builds: OrderedDict[str, asyncio.Task] = OrderedDict()
        self.reading: OrderedDict[str, tuple[float, asyncio.Task]] = OrderedDict()  # Pages on their way, shared by every call that wants them.
        self.vectors: OrderedDict[str, list[float]] = OrderedDict()
        self.site_hosts: set[str] = set()  # Hosts given to us by a request; never sent to outside services.
        self.version: OrderedDict[str, str] = OrderedDict()  # query -> the one version it turned out to be about
        self.cut: OrderedDict[str, Doc] = OrderedDict()  # Pages known only from the first part that came with a search result.
        self.chosen: dict[str, tuple[str, list[str]]] = {}  # url + query -> (need, passages chosen while ranking)
        self.hints: OrderedDict[str, tuple[int, str]] = OrderedDict()  # url + query -> (place, what the role needs)
        self.seen_urls: OrderedDict[str, set[str]] = OrderedDict()  # Open-web results -> words of the question that found them.
        self.trace: list[dict] = []

    async def prepare(self) -> None:
        """Everything slow that can be done before the first question."""
        await asyncio.gather(*([self.llm.warm_up()] if isinstance(self.llm, Gemini) else []), *(i.prepare() for i in self.indexes if hasattr(i, "prepare")), return_exceptions=True)

    # ---- Pages -------------------------------------------------------------

    @staticmethod
    def _key(url: str, account: Account | None) -> str:
        who = hashlib.sha256(account.model_dump_json().encode()).hexdigest() if account else ""
        return f"{who}|{url.split('#')[0]}"

    async def _fetch(self, url: str, account: Account | None, seconds: float) -> Fetched:
        """Get a page, starting a second download beside the first if that one seems stuck. The first to finish wins."""
        get = lambda s: asyncio.create_task(self.fetcher.get(url, s, account, is_login_wall))
        tasks = {get(seconds)}
        try:
            done, _ = await asyncio.wait(tasks, timeout=STALL_SECONDS)
            if not done and not account:  # Never sign in twice.
                tasks.add(get(seconds - STALL_SECONDS))
            waiting = set(tasks)
            while True:
                done, waiting = await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
                good = next((t for t in done if not t.exception()), None)
                if good or not waiting:
                    return (good or done.pop()).result()
        finally:
            for t in tasks:
                t.cancel()

    async def _read(self, url: str, account: Account | None, seconds: float) -> tuple[int, Doc, bool]:
        """Download and parse a page once, even if the call that asked for it runs out of time.

        find gives up on a slow filing after a few seconds; the inspect that follows then finds it nearly ready instead of starting again."""
        key = self._key(url, account)

        async def run() -> tuple[int, Doc, bool]:
            page = await self._fetch(url, account, max(seconds, READ_SECONDS))
            return page.status, await self._build(page), "<script" in page.text.lower()

        started, task = self.reading.get(key, (0.0, None))
        if task is None or (task.done() and (time.monotonic() - started > 300 or task.cancelled() or task.exception())):
            task = asyncio.create_task(run())
            task.add_done_callback(lambda t: t.cancelled() or t.exception())  # Nobody may be waiting for a failure any more.
            self.reading[key] = (time.monotonic(), task)
            self.reading.move_to_end(key)
            # Forget finished pages only: cancelling one on its way would fail the call that is waiting for it.
            for old in [k for k, (_, t) in self.reading.items() if t.done()][:max(0, len(self.reading) - 200)]:
                del self.reading[old]
        done, _ = await asyncio.wait({task}, timeout=seconds)
        if not done:
            raise EngineError("internal", "The page took too long to load.")
        if self.reading.get(key, (0, None))[1] is task:  # From here on the page cache holds it.
            del self.reading[key]
        if task.cancelled():
            raise EngineError("internal", "Reading the page was interrupted.")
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
            if e.code == "blocked" or e.code == "not_found" and not (outside_help and key in self.cut):
                raise
            failure = e
        if failure and not (doc and doc.walled):
            left = seconds - (time.monotonic() - started) + 3
            rescued = None
            if outside_help and self.tavily and not account and host not in self.site_hosts and left > 1.5:
                rescued = await self._extract(url, left)
            if outside_help and not account:
                rescued = rescued or self.cut.get(key)
            if rescued:
                doc = rescued
            elif doc and doc.slices and failure.code == "unsupported":
                add_warning(doc.warnings, "partial", failure.message)
            else:
                raise failure
        doc.made = time.monotonic()
        self.docs[key] = doc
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

    async def _from_search(self, hit: Hit) -> Doc:
        """A page that refused us or was too slow, from the text that came with the search result."""
        # Short enough for a thread, rather than waiting behind big filings for a worker process.
        doc = await asyncio.to_thread(build_doc, Fetched(hit.url, 200, "text/markdown", hit.text))
        doc.made = time.monotonic()
        doc.title, doc.date = hit.title or doc.title, doc.date or hit.date
        add_warning(doc.warnings, "partial", "Read through a text extraction service because the site blocked a direct visit; hidden text could not be checked.")
        if len(hit.text) < TEXT_MAX:  # Complete, so inspect and open can use it as well.
            self.docs.setdefault(self._key(hit.url, None), doc)
        else:
            add_warning(doc.warnings, "partial", "Only the first part of this page could be read.")
            self.cut[self._key(hit.url, None)] = doc
            while len(self.cut) > 200:
                self.cut.popitem(last=False)
        return doc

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

    async def _embed(self, texts: list[str], kinds: list[str], seconds: float) -> list[list[float]]:
        keys = [hashlib.sha256((kind + t).encode()).hexdigest() for kind, t in zip(kinds, texts)]
        missing = [i for i, k in enumerate(keys) if k not in self.vectors]
        found = await self.llm.embed([texts[i] for i in missing], [kinds[i] for i in missing], seconds) if missing else []
        have = dict(zip(missing, found))
        out = [have.get(i) or self.vectors[k] for i, k in enumerate(keys)]
        for k, v in zip(keys, out):
            self.vectors[k] = v
        while len(self.vectors) > 20000:
            self.vectors.popitem(last=False)
        return out

    async def rank_slices(self, query: str, slices: list[Slice], seconds: float, shortlist: int = 24, vectors: bool = True) -> dict[int, float]:
        """Score slices by keyword and meaning. Keywords alone if vectors are unavailable."""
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
                # The question and the passages travel in one request.
                q, *vs = await self._embed([query, *(slices[i].content for i in chosen)], ["RETRIEVAL_QUERY"] + ["RETRIEVAL_DOCUMENT"] * len(chosen), seconds)
                near = await asyncio.to_thread(vector_rank, q, dict(zip(chosen, vs)))
            except LLMUnavailable:
                log.warning("No vectors; ranking by keywords only")
        return merge(words, near)

    # ---- find --------------------------------------------------------------

    async def _site_search(self, template: str, query: str, account: Account | None, seconds: float) -> list[Hit]:
        page = await self.fetcher.get(site_search_url(template, query), seconds, account, None)
        self.trace.append({"site_search": page.url, "status": page.status, "type": page.content_type, "body": page.text[:3000]})
        return parse_site_results(page) if page.status < 400 else []

    async def find(self, req: FindRequest) -> dict:
        end = time.monotonic() + FIND_SECONDS
        left = lambda: end - time.monotonic()
        max_age = req.freshness.max_age_days if req.freshness else None
        if req.source:
            self.site_hosts.add(urlsplit(req.source.search_url).hostname or "")

        async def search(q: str, domain: str | None = None) -> list[Hit]:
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

        first, named = asyncio.create_task(search(req.query)), [asyncio.create_task(lookup(i)) for i in self.indexes if not req.source]
        marks = [("start", left())]
        needs, extra = await self.roles.plan(req.query, req.role, 5 if req.source else 2)
        if not req.role and not req.source:
            seen = await first
            needs, extra = await self.roles.resolve(req.query, [clip(f"- {h.title} ({urlsplit(h.url).hostname}): {h.snippet}", 420) for h in seen[:8] if not looks_like_instruction(h.snippet)])
        plain = " ".join(terms(req.query)[:6])
        # A site's own search is free and literal, so also try the bare words and the role itself.
        more = [f"{plain} {req.role}", plain, *(f"{plain} {w}" for w in terms(req.role)[:6])] if req.source and req.role else [plain] if req.source and plain != req.query.lower() else []
        found = await first
        # A product's own site states its facts first-hand, so look there for what this role needs.
        own = own_site(req.query, found) if req.role and extra and not req.source else None
        original_site = self.roles.sites.get(req.query, "") if extra and not req.role and not req.source and PUBLISHED.search(req.query) else ""
        general = not (req.role or req.source or req.account or original_site or any(h for t in named if t.done() for h in t.result()) or DOCUMENT.search(req.query))
        own_searches = [extra[0], *(f"{subject(req.query)} {w}" for w in usual_for(req.role)[1][:1])] if own else []
        # One slow search must not use up the time needed to read the pages.
        also = [asyncio.create_task(c) for c in [*(search(q) for q in [*extra, *more]), *([search(q, own) for q in own_searches] if own else []), *([search(extra[0], original_site)] if original_site else []),
                                                         # General knowledge: the encyclopedia is often missing from a web search.
                                                         *([search(whole_table(req.query), "en.wikipedia.org")] if general else [])]]
        if also:
            await asyncio.wait(also, timeout=max(1, left() - 9.5))
        lists = [found, *(t.result() for t in also if t.done())]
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
        guessed: list[str] = []
        if needs and not req.role:
            # Pages seen for a closely related question count too: this year's file leads to last year's.
            asked = set(terms(req.query))
            related = [u for u, words in self.seen_urls.items() if len(asked & words) >= 0.6 * len(asked)]
            for u in other_editions([*(hits[k].url for k in sorted(hits, key=lambda k: -base[k])[:14]), *related], " ".join(extra) if re.search(r"\b20\d\d\b", " ".join(extra)) else needs):
                hits.setdefault(canonical(u), Hit(u))
                base[canonical(u)] = max(base.get(canonical(u), 0), 0.2)
                guessed.append(canonical(u))
        translated: dict[str, str] = {}
        if not req.source and req.query.isascii():  # An English question is better served by the English edition of the same page.
            for k in sorted(hits, key=lambda k: -base[k])[:14]:
                if en := english_edition(hits[k].url):
                    translated[k] = canonical(en)
                    hits.setdefault(canonical(en), Hit(en, hits[k].title))
                    base[canonical(en)] = base.get(canonical(en), 0) + base[k]
                    guessed.append(canonical(en))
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
        for k, t in tasks.items():
            if t.done() and not t.cancelled() and not t.exception():
                docs[k] = t.result()
            elif len(hits[k].text) > 400 and not req.source and not req.account:  # The search service could read it, so inspect can too.
                t.cancel()
                docs[k] = await self._from_search(hits[k])
            else:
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
                    if len(name) >= 3 and name <= asked and same_owner(urlsplit(url).hostname or "", urlsplit(docs[k].url).hostname or "") and canonical(url) not in docs:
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
        if not req.source:
            # One article under several addresses ("FIFA_2022", "World_Cup_2022") is one result: keep the address read most completely.
            article: dict[tuple[str, str], str] = {}
            for k in [k for k in order if k in docs and docs[k].cleaned and docs[k].title]:
                name = (urlsplit(docs[k].url).hostname or "", re.sub(r"\s[-|\u2013\u2014]\s[^-|\u2013\u2014]+$", "", docs[k].title).lower())
                other = article.setdefault(name, k)
                if other == k:
                    continue
                a, b = shingles(docs[k].cleaned.text), shingles(docs[other].cleaned.text)
                if a and b and len(a & b) > 0.6 * min(len(a), len(b)):
                    better = k if len(a) > 1.2 * len(b) else other
                    base[better] = max(base[k], base[other])
                    article[name] = better
                    order.remove(other if better == k else k)
        if general and self.tavily and left() > 8:
            # A page named by the question's own words, of which only the first part came with the search: get the rest.
            asked, names = set(terms(req.query)), {}
            for k in order:
                title = re.sub(r"\s[-|\u2013\u2014]\s[^-|\u2013\u2014]+$", "", docs[k].title) if k in docs else ""
                if k in docs and docs[k] is self.cut.get(self._key(hits[k].url, None)) and len(terms(title)) >= 3 and set(terms(title)) <= asked and self._subject_table(req.query, docs[k]) is None:
                    names.setdefault(title.lower(), k)
            chosen = sorted(names.values(), key=lambda k: -len(terms(docs[k].title)))[:2]
            for k, doc in zip(chosen, await asyncio.gather(*(self._extract(hits[k].url, 3) for k in chosen))):
                if doc:
                    doc.made, docs[k] = time.monotonic(), doc
                    self.docs[self._key(hits[k].url, None)] = doc
        site = lambda k: urlsplit(docs[k].url).hostname or ""
        order = [k for k in order if not (k in translated and translated[k] in docs and translated[k] not in unread | slow)]
        order = [k for k in order if not (k in guessed and k in unread | slow and k in translated.values())]
        order = [k for k in order if k in docs and not any(w["code"] == "not_found" for w in docs[k].warnings)]
        twin: set[tuple[str, str]] = set()  # /limits/ and /limits/index.md are one page.
        order = [k for k in order if not ((p := (site(k), re.sub(r"/index\.\w+$|/$", "", urlsplit(docs[k].url).path) + urlsplit(docs[k].url).query)) in twin or twin.add(p))]
        if not re.search(r"\b(?:benchmark|dataset|quiz|questions?|flashcards?)\b", req.query, re.I):
            # Test sets come with someone's answers, not with the source of the facts.
            order = [k for k in order if not is_answer_key(docs[k].text)] or order
        same: set[str] = set()  # One page can be linked under several addresses.
        order = [k for k in order if not ((p := docs[k].text or k) in same or same.add(p))]

        dates = {k: docs[k].date or hits[k].date for k in order}
        for h in exact:  # The regulator's own index gives the filing date.
            if canonical(h.url) in dates:
                dates[canonical(h.url)] = h.date
        path = lambda k: re.sub(r"(?:/index\.\w+)?/?$", "", urlsplit(docs[k].url).path)
        live = {path(k) for k in order if not PREVIEW.search(site(k) + ".")}
        order = [k for k in order if not (PREVIEW.search(site(k) + ".") and path(k) in live)]  # A preview copy of a page we have.
        if max_age:
            oldest = (date.today() - timedelta(days=max_age)).isoformat()
            order = [k for k in order if not dates[k] or dates[k] >= oldest]
        if not order:
            return {"results": []}

        prints = {k: shingles(docs[k].cleaned.text) if docs[k].cleaned else set() for k in order}
        copied = {k: not OFFICIAL.search(site(k)) and any(
            site(o) != site(k) and prints[k] and prints[o] and len(prints[k] & prints[o]) > 0.25 * min(len(prints[k]), len(prints[o])) for o in order) for k in order}
        # Unofficial copies of an official text that is also in the results say so.
        original = {k: next((docs[o].url for o in order if o != k and copied[k] and OFFICIAL.search(site(o)) and not same_owner(site(o), site(k)) and prints[o] and len(prints[k] & prints[o]) > 0.4 * min(len(prints[k]), len(prints[o]))), None) for k in order}
        trust = await asyncio.to_thread(lambda: {k: trust_score(docs[k].url, docs[k].cleaned or Cleaned("", [], [], []), copied[k]) for k in order})

        row_in = {k: i for k in order if (i := self._subject_table(req.query, docs[k])) is not None} if general else {}
        owner: list[str] = []
        pool: list[Slice] = []
        want = " ".join([req.query, needs, *extra])
        for k in order:
            sl = docs[k].slices
            keep = range(len(sl)) if len(sl) <= 40 else sorted(set(keyword_rank(want, [s.content for s in sl], [s.title for s in sl])[:40]) | {0} | ({row_in[k]} if k in row_in else set()))
            for i in keep:
                owner.append(k); pool.append(sl[i])
        # Gemini reads the likeliest passages of every page next, so vectors here would only use up their small daily allowance.
        scores = await self.rank_slices(want, pool, min(2, left() - 6.5), 8, vectors=not self.llm)
        marks.append(("scored", left()))
        best: dict[str, list[int]] = {}
        for i in sorted(scores, key=lambda i: -scores[i]):
            best.setdefault(owner[i], []).append(i)
        total = {k: (scores[best[k][0]] if k in best else 0) + 0.4 * base[k] + 0.15 * trust[k][0] for k in order}
        order.sort(key=lambda k: -total[k])

        cards, words, shown = [], set(terms(want)), {}
        for n, k in enumerate(order[:40 if req.source else 12]):  # A site's own pages are short, so Gemini can judge all of them.
            mine = best.get(k, [])
            if k in row_in:  # Show the row asked about.
                table = docs[k].slices[row_in[k]]
                mine = [i for i, s in enumerate(pool) if s is table and owner[i] == k] + [i for i in mine if pool[i] is not table]
            # Beside the best passage, the best one for each thing the reader needs, so a complete page can be told from a partial one.
            for part in [p for p in re.split(r"[?;]", needs) if len(terms(p)) > 1][:3] if req.role else []:
                if len(mine) > 3 and (hit := keyword_rank(part, [pool[i].content for i in mine], [pool[i].title for i in mine])):
                    mine = [mine[0], *dict.fromkeys([mine[hit[0]]] if hit[0] else []), *(i for n, i in enumerate(mine) if n and n != hit[0])]
            # The likeliest pages show more passages, so that one request can choose the page and the place in it.
            shown[n] = mine[:6 if n < 5 else 4 if req.role else 3]
            tops = [pool[i].content for i in shown[n]]
            cards.append({"id": n, "title": docs[k].title or hits[k].title, "url": docs[k].url, "date": dates[k],
                          "signals": "; ".join((["the exact document the query names, from the official register"] if k in exact_keys else []) + trust[k][1] + (["unofficial copy"] if original[k] else []) + (["needs a login"] if docs[k].walled else []) + (["the official site that publishes the original"] if original_site and (urlsplit(docs[k].url).hostname or "").removeprefix("www.").endswith(original_site.removeprefix("www.")) else []) + (["the subject's own website"] if own and (urlsplit(docs[k].url).hostname or "").endswith(own) else [])),
                          "passages": "\n---\n".join(f"P{i + 1}: " + excerpt(t, words, 1300 if i == 0 else 700) for i, t in enumerate(tops)) or clip(hits[k].snippet, 400)})
        ranked = await self.roles.order(req.query, req.role, needs, cards, max(0.5, min(8, left() - 0.5)))
        marks.append(("ordered", left()))
        log.info("find timing %s ranked=%d", " ".join(f"{b[0]}={a[1] - b[1]:.1f}s" for a, b in zip(marks, marks[1:])), len(ranked))
        reasons = {order[i]: why for i, why in ranked}
        final = [order[i] for i, _ in ranked] + [k for k in order if k not in reasons]
        # An agent will read the first result, so it must be a page we could open; previews of a site come after the real one.
        # What visitors wrote comes after pages somebody stands behind, unless visitors' views are wanted.
        posts = lambda k: not req.source and not BY_PEOPLE.search(req.query) and sum(s.tokens for s in docs[k].slices if s.user) > 0.5 * sum(s.tokens for s in docs[k].slices)
        final.sort(key=lambda k: 1.5 * (k in unread) + (k in slow) + 2 * posts(k) + 2 * bool(PREVIEW.search(site(k) + ".")) + 4 * (k not in reasons))
        published = lambda k: bool(original_site) and not TICKET.search(docs[k].url) and any(same_owner(h, original_site) for h in (site(k), urlsplit(hits[k].url).hostname or ""))
        # Asked for the official word, trackers and news about it come after the site that published it.
        if original_site and re.search(r"\b(?:official|proceedings|announcement|release notes|front matter)\b", req.query, re.I):
            final.sort(key=lambda k: not (k in reasons and k not in unread | slow and published(k)))
        # Asked when a version came out, a page that gives the day comes before one that only describes the version.
        # The publisher's announcement counts even if Gemini did not list it.
        announces = lambda k: published(k) and bool(re.search(r"releas", docs[k].title, re.I))
        about = next((v[0] for text in (*extra[:1], needs, req.query) if len(v := versions(text)) == 1), None) if not req.source else None
        if about and DATED.search(req.query):
            self.version[req.query] = about
            while len(self.version) > 2000:
                self.version.popitem(last=False)
            gives = {k for k in final if (k in reasons or announces(k)) and k not in unread | slow and states_date_of(about, docs[k].text)}
            final.sort(key=lambda k: (k not in gives, not published(k)))
        # Asked for a table, a page whose table has the subject's row comes before pages about the subject.
        final.sort(key=lambda k: not (k in row_in and k not in unread | slow))
        # When the question names one document and a public register has it, that document is the first result.
        final.sort(key=lambda k: k not in exact_keys[:1])
        # Paid lists that copy each other go last, but stay listed.
        final.sort(key=lambda k: trust[k][0] < 0.4 and "earns from its links" in trust[k][1])

        need = req.query + (f" (the reader's role is {req.role}; they need to know: {needs or '; '.join(extra)})" if req.role else f" ({needs})" if needs else "")
        for place, k in enumerate(final[:10]):
            for address in {canonical(docs[k].url), canonical(hits[k].url)}:  # An old address may lead to a new one; the reader can come with either.
                hint = f"{address}|{req.query}"
                before = self.hints.get(hint, (99, ""))
                if place < before[0]:
                    self.hints[hint] = (place, need)
                elif place == before[0] and need not in before[1]:
                    self.hints[hint] = (place, f"{before[1]}\nAnd also: {need}")
        # The ranking request may already have found the passage in its first page; inspect then need not ask again.
        card, numbers = self.roles.passages.get((req.query, req.role or ""), (None, []))
        if ranked and card is not None and card in shown and order[card] == final[0]:
            key = f"{canonical(docs[final[0]].url)}|{req.query}"
            self.chosen[key] = (self.hints[key][1], [pool[shown[card][n - 1]].slice_id for n in numbers if n <= len(shown[card])])
        while len(self.chosen) > 2000:
            self.chosen.pop(next(iter(self.chosen)))
        while len(self.hints) > 2000:
            self.hints.popitem(last=False)

        # When the first page was seen to state the answer, more pages only add text to read. Within one site, pages can contradict each other, so all are shown.
        top = final[0]
        settled = not req.source and not req.account and (top in reasons or top in row_in) and top not in unread | slow and not docs[top].walled and (
            # Only an authority settles it: the publisher or the subject's own site where there is one, and never a forum post.
            not (original_site and not published(top)) and not (own and not same_owner(site(top), own)) and not posts(top)) and (
            bool(ranked and card is not None and card in shown and order[card] == top and numbers) or top in row_in or top in exact_keys[:1])
        results = []
        for k in final[:1 if settled else SITE_RESULTS_MAX if req.source and len(ranked) >= 2 else RESULTS_MAX if len(ranked) >= 2 else 10]:
            why = reasons.get(k) or self._why(req.query, docs[k], [pool[i] for i in best.get(k, [])[:1]], hits[k])
            notes = [x for x in trust[k][1]] + ([f"unofficial copy; cite the official text: {original[k]}"] if original[k] else [])
            results.append({"url": tidy(docs[k].url if urlsplit(docs[k].url).hostname == urlsplit(hits[k].url).hostname and not docs[k].walled else hits[k].url),
                            "title": docs[k].title if docs[k].title and not docs[k].walled and k not in exact_keys else hits[k].title, "date": dates[k], "trust": trust[k][0],
                            "why": clip(clip(why, 110) + (f" ({'; '.join(notes)})" if notes else ""))})
        return {"results": results}

    @staticmethod
    def _subject_table(query: str, doc: Doc) -> int | None:
        parts = [(i, s.title, s.content, s.kind) for i, s in enumerate(doc.slices)]
        found = subject_table(query, [p[:3] for p in parts if p[3] == "table"], doc.title)
        return found if found is not None else flat_table(query, [p[:3] for p in parts if p[3] != "table"], doc.title)

    @staticmethod
    def _why(query: str, doc: Doc, tops: list[Slice], hit: Hit) -> str:
        if doc.walled:
            return "This page needs a login to read."
        wanted = set(terms(query))
        text = tops[0].content.split("\n\n", 1)[-1] if tops else hit.snippet
        sentences = split_sentences(text) or [hit.title]
        return max(sentences, key=lambda s: len(wanted & set(terms(s))))

    # ---- inspect and open --------------------------------------------------

    async def inspect(self, req: InspectRequest) -> dict:
        end = time.monotonic() + INSPECT_SECONDS
        left = lambda: end - time.monotonic()
        doc = await self.load(req.url, req.account, 11)
        cut = None if req.account else self.cut.get(self._key(req.url, None))
        if cut and cut is not doc and (i := self._subject_table(req.query, cut)) is not None:
            # Each way of reading a page can lose a table. Take the reading whose table is closest to the one asked for.
            strange = lambda s: len(set(terms(s.title)) - set(terms(f"{req.query} {doc.title}")))
            j = self._subject_table(req.query, doc)
            if j is None or strange(cut.slices[i]) < strange(doc.slices[j]):
                doc, cut.made = cut, time.monotonic()
                self.docs[self._key(req.url, None)] = cut
        slices, warnings = doc.slices, list(doc.warnings)
        # inspect is not told the reader's role, so recall it from the find that led here.
        bundle: Slice | None = None
        place, need = self.hints.get(f"{canonical(req.url)}|{req.query}", (0, req.query))
        # A statement or standings table asked for by name needs no second opinion, and Gemini requests are scarce.
        sure = named_tables(req.query, [(i, s.title, s.content) for i, s in enumerate(slices) if s.kind == "table"], doc.title) if "the reader's role is" not in need else []
        if not sure and "the reader's role is" not in need and (flat := self._subject_table(req.query, doc)) is not None:
            sure = [flat]
        opinion = len(slices) > CHOICES and bool(CASE.search(req.query))
        for_need, ids = self.chosen.get(f"{canonical(req.url)}|{req.query}", ("", []))
        where = {s.slice_id: i for i, s in enumerate(slices)}
        chosen = [where[x] for x in ids if x in where] if for_need == need and not sure and "the reader's role is" not in need and not opinion else []  # A role has several questions: look at the whole page.
        # On a short page Gemini reads every passage anyway, so vectors would only use up the daily allowance.
        scores = await self.rank_slices(need, slices, min(3.5, left() - 2), vectors=len(slices) > CHOICES and not sure and not chosen)
        order = sorted(range(len(slices)), key=lambda i: (-scores.get(i, 0), i))
        if len(slices) > 3 and req.query.strip():
            top = sorted(order[:CHOICES_LONG if opinion else CHOICES])  # In page order, so the page's own structure helps the choice.
            picked = sure or chosen or ([top[i] for i in await self.roles.order_slices(need, [slices[i].content for i in top], max(0.3, min(6, left())), opinion)] if place < 1 else [])
            if not picked and place < 1 and len(slices) <= CHOICES:  # Gemini gave no order, so meaning has to come from vectors after all.
                scores = await self.rank_slices(need, slices, min(3.5, left()))
                order = sorted(range(len(slices)), key=lambda i: (-scores.get(i, 0), i))
            if not picked:  # No opinion from the model: at least keep footnotes and link lists from going first.
                order.sort(key=lambda i: bool(BACK_MATTER.search(slices[i].title)))
                if place < 1:  # Offer the best few together: the top one may be a bare heading that repeats the question.
                    # Text may come from anywhere on the page, a table only if it is the best passage itself.
                    bundle = self._bundle([slices[i] for i in order if scores.get(i, 0) > 0 and (slices[i].kind != "table" or i == order[0])], slices, 4)
            # "When was it released" is usually answered in the first lines of an announcement.
            if picked and not sure and DATED.search(req.query) and 0 not in picked[:3] and slices[0].tokens <= 330 and ANY_DATE.search(slices[0].content):
                picked = [picked[0], 0, *picked[1:]]
            if not sure and (version := self.version.get(req.query)):
                day = [i for i, s in enumerate(slices) if states_date_of(version, s.content)]
                if day and not set(day) & set((picked or order)[:1]):
                    first_ = min(day, key=lambda i: (order.index(i), i))
                    picked = [first_, *[i for i in picked if i != first_]]
            order = picked + [i for i in order if i not in set(picked)]
            # A section headed with the very thing asked about belongs in the answer, beside sections on its siblings.
            asked = set(terms(req.query))
            own = [i for i in top if (h := set(terms(slices[i].title.split(" > ")[-1]))) and " > " in slices[i].title and h <= asked]
            if picked and own and not sure and not set(own) & set(picked[:3]):
                own.sort(key=lambda i: (not re.search(r"\d", slices[i].content.split("\n\n", 1)[-1]), slices[i].kind != "table", -scores.get(i, 0)))
                picked.insert(1, own[0])
                order = picked + [i for i in order if i not in set(picked)]
            bundle = self._bundle([slices[i] for i in picked], slices, room=OPINION_MAX if opinion else BUNDLE_MAX) if picked else bundle
            if sure and (parts := [f for i in sure if (f := self._rows(slices[i], subject_rows(req.query, slices[i].title, slices[i].content, doc.title)))]):
                bundle = self._join(parts) or parts[0]
        if len(slices) > OUTLINE_MAX:
            order = order[:OUTLINE_MAX]
            add_warning(warnings, "other", f"Showing the {OUTLINE_MAX} most relevant of {len(slices)} sections. Inspect again with another query to see others.")
        repeated = {s.title for i, s in enumerate(slices) if any(o.title == s.title for o in slices[i + 1:])}
        listed = [{"slice_id": s.slice_id, "kind": s.kind, "title": self._label(s, req.query, s.title in repeated), "tokens": s.tokens} for s in (slices[i] for i in order)]
        if bundle:
            listed.insert(0, {"slice_id": bundle.slice_id, "kind": bundle.kind, "title": bundle.title, "tokens": bundle.tokens})
        return {"outline": listed, "warnings": warnings}

    @classmethod
    def _bundle(cls, picked: list[Slice], page: list[Slice] | None = None, count: int = 3, room: int = BUNDLE_MAX) -> Slice | None:
        """The best few passages under one ID, unchanged, for answers that are spread over a page."""
        chosen: list[Slice] = []
        for s in picked[:count]:
            # Two parts of one long table, such as two countries' rows, may fill the larger size.
            most = BUNDLE_WITH_TABLES if s.kind == "table" and any(c.title == s.title for c in chosen) else room
            if not chosen or sum(c.tokens for c in chosen) + s.tokens <= most:
                chosen.append(s)
        if page:
            place = {s.slice_id: i for i, s in enumerate(page)}
            for s in chosen[:]:  # An introduction without the table right below it leaves out the figures.
                below = page[place[s.slice_id] + 1:][:1]
                if below and any(n.kind == "table" and n.title == below[0].title for n in page[place[s.slice_id] + 2:][:1]):
                    continue  # The first part of a very long table is not "the table".
                if s.kind == "section" and below and below[0].kind == "table" and below[0] not in chosen \
                        and (below[0].title + " > ").startswith(s.title + " > ") and sum(c.tokens for c in chosen) + below[0].tokens <= BUNDLE_WITH_TABLES:
                    chosen.append(below[0])
            chosen.sort(key=lambda s: place[s.slice_id])  # "Additionally, ..." makes no sense before what it adds to.
        return cls._join(chosen)

    @staticmethod
    def _rows(s: Slice, rows: list[int]) -> Slice | None:
        """A long table cut down to its column names and the rows asked about, each word for word. The ID says which rows."""
        lines = s.content.split("\n")
        top = next((n for n, l in enumerate(lines) if re.match(r"\|(?: --- \|)+", l)), None)
        if top is None or not rows or min(rows) <= top or max(rows) >= len(lines) or len(lines) - top < 15 or len(rows) > 8:
            return None
        head = lines[:top + 1]
        if len(lines) > top + 1 and not re.search(r"\d", re.sub(r"(?:19|20)\d\d", "", lines[top + 1])) and top + 1 not in rows:
            head.append(lines[top + 1])  # Column names under a merged heading.
        content = "\n".join([*head, *(lines[n] for n in rows)]) + f"\n\n[{len(lines) - top - 1 - len(rows)} other rows left out; open {s.slice_id} for the whole table]"
        return Slice(f"{s.slice_id}~{'.'.join(map(str, rows))}", s.kind, s.title, content, tokens(content), s.user)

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
        for p in parts:
            whole, _, rows = p.partition("~")
            if whole in by_id and re.fullmatch(r"\d{1,4}(?:\.\d{1,4}){0,7}", rows) and (s := cls._rows(by_id[whole], [int(n) for n in rows.split(".")])):
                by_id[p] = s
        if len(parts) > 8 or len(set(parts)) < len(parts) or any(p not in by_id for p in parts):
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
