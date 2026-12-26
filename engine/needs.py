"""What someone in a job has to know about a product or company: facts a page can state, how to search for each, and how to tell that a passage states it."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from urllib.parse import urlsplit

from .rank import keyword_rank, terms
from .search import Hit, owner_of, same_owner
from .slice import Slice

# "For encryption at rest, see Data protection." says where to read about it, not that it is so.
_ELSEWHERE = re.compile(r"(?:^|(?<=[.!?\n]))[\s>*\u2022(\[-]*(?:(?:for|to)\b[^.\n]{0,160}?,\s*)?(?:please )?(?:see|refer to|consult|learn (?:more|about|how)|read (?:more|about)|find out)\b[^.\n]*", re.I)


@dataclass(frozen=True)
class Need:
    fact: str
    search: str = ""  # words to search with, beside the name of the subject
    words: str = ""  # words a passage that states it is likely to use
    proof: str = ""  # what such a passage must contain: a price is not stated without an amount

    def shown_by(self, text: str) -> bool:
        return not self.proof or re.search(self.proof, _ELSEWHERE.sub(" ", text), re.I) is not None


@dataclass(frozen=True)
class Job:
    names: str  # how the names of such roles begin
    page: str  # which of PAGES holds its facts
    search: str  # what to search the open web for, beside the name of the product
    home: str  # words in the address or title of such a page
    needs: tuple[Need, ...]  # what the job checks first, the most important first
    no_code: tuple[Need, ...] = ()  # the same for a product that customers do not run their own programs on
    weights: tuple[float, ...] = (1.0, 0.4, 0.3, 0.2)  # how much each fact counts for the first page; the one needed most usually outweighs any other


# The pages of a maker's website that hold the facts about a product.
PAGES = {
    "prices": "what it costs and what is free or included",
    "limits": "its largest sizes, longest times and highest rates",
    "security": "how customers are kept apart, how data is encrypted and how fast weaknesses are fixed",
    "terms": "its contract terms, where data is stored and which standards it meets",
    "support": "its uptime promise and support times",
}
PRICE = Need("the price per unit or seat", "pricing", "price prices pricing cost per user seat month request hour GB rate $ USD", r"[$\u20ac\u00a3\u20b9\u00a5]\s?\d|\d\s?(?:USD|EUR|GBP|INR|dollars|cents)\b")
def _event(words: str) -> str:
    """Something that happened: the word with a year near it. "Prevents unauthorized access" is not a breach."""
    return rf"\b(?:{words})[\s\S]{{0,250}}?\b20[0-3]\d\b|\b20[0-3]\d\b[\s\S]{{0,250}}?\b(?:{words})"


_SIZE = r"\d[\d,.]*\s?(?:[KMGTP]i?B|(?:kilo|mega|giga|tera|kibi|mebi|gibi|tebi)bytes?|v?CPUs?|cores?|characters|items|rows)\b"
_TIME = r"\d[\d,.]*[ -]?(?:ms|milliseconds?|s|secs?|seconds?|mins?|minutes?|h|hours?|days?)\b"
_SIZES = Need("its largest sizes: the most memory, CPU, storage or data that one unit may have", "maximum memory CPU size limits", "maximum memory CPU vCPU GB GiB MB size limit up to configure", _SIZE)
_TIMES = Need("the longest running time or timeout", "maximum timeout duration", "timeout maximum duration execution time minutes seconds hours limit", _TIME)
_RATES = Need("the request and rate limits", "rate limits quotas requests per second", "requests per second minute rate limit limits concurrent concurrency quota throttled",
              r"\d[^\n|]{0,60}\b(?:requests?|connections?|calls|messages|concurren\w+|per (?:second|minute|hour|day))\b|\b(?:requests?|concurren\w+|rate|quota)\b[^\n]{0,80}\d")
JOBS = (
    Job("financ account budget procure purchas buyer controller", "prices", "pricing", r"pric(?:e|es|ing)|plans|rates", (
        PRICE,
        Need("what is free or included each month", "free tier included per month", "free tier included allowance first per month no charge", r"\d[^\n]{0,70}\b(?:free|included)\b|\b(?:free|includ\w+|no (?:extra |additional )?(?:cost|charge))\b[^\n]{0,90}\d"),
        Need("the minimum charge or commitment", "minimum charge commitment billing terms", "minimum monthly annual commitment committed contract term upfront", r"\bminimum\b|\bcommit(?:ment|ted)|\bannual(?:ly)?\b|\bup-?front\b"))),
    Job("engineer develop architect sre devops reliab program technical", "limits", "limits", r"limits?|quotas?|specifications?|specs", (_SIZES, _TIMES, _RATES), (_RATES, _SIZES, _TIMES)),
    Job("securit ciso infosec cyber", "security", "security isolation encryption", r"security|trust|isolation|encryption", (
        Need("how one customer's data and code are kept apart from another customer's", "security model isolation", "isolated isolation isolates isolate sandbox sandboxed boundary separate tenant tenants virtual machine hypervisor never shared other customers accounts",
             r"[^.\n]*\b(?:isolat|sandbox|separat|boundar|never shared|not shared)[^.\n]*\b(?:each|every|other|another|between|own|outside|prevent\w*|across|accounts?|customers?|tenants?)\b|\b(?:each|every|other|another|between|own|prevent\w*|across|customers?|tenants?)\b[^.\n]*\b(?:isolat|sandbox|separat|boundar|never shared|not shared)"),
        Need("how data is encrypted and whether customers can hold the keys", "encryption at rest customer managed keys", "encrypted encrypt encryption rest transit key keys KMS customer managed AES", r"\bencrypt"),
        Need("how fast weaknesses are fixed", "vulnerability patching security updates", "patch patches patched patching vulnerability vulnerabilities fix fixed hours days weekly updates released", r"\b(?:patch|vulnerab|security update|security fix)[\s\S]{0,400}?(?:\d+[ -]?(?:hours?|days?|weeks?)|\bwithin (?:hours|days)|\bweekly\b|\bdaily\b|\bautomatic)"),
        Need("past breaches", "data breach security incident", "breach breached unauthorized access incident exposed attacker disclosed affected customers", _event("breach|unauthori[sz]ed|compromised|exposed|leaked|stole|security incident"))),
        weights=(1.0, 0.8, 0.3, 0.2)),  # Who holds the keys is asked as often as what separates customers.
    Job("legal lawyer attorney counsel complian privacy", "terms", "terms data retention compliance", r"terms|legal|privacy|compliance|dpa|trust", (
        Need("where data is stored and for how long", "data residency retention period", "data stored region location residency retention retained kept days deleted", r"\b(?:retain|retention|resid(?:es|ency)|stored in|deleted)\b"),
        Need("the limit of liability and the notice period", "terms of service liability termination notice", "liability liable exceed damages terminate termination notice days written", r"\bliab|\bnotice\b|\bterminat"),
        Need("the laws and standards it meets", "compliance certifications", "GDPR HIPAA SOC ISO PCI certified certification compliance regulation law audit", r"\b(?:GDPR|HIPAA|SOC ?\d|ISO[ /]?\w*|PCI|FedRAMP|CCPA|certifi\w+)\b"))),
    Job("sales market", "prices", "pricing", r"pric(?:e|es|ing)|plans|rates", (
        PRICE,
        Need("what each plan includes", "plans compare features", "plan plans includes features free pro business enterprise tier", r"\b(?:plans?|tiers?|editions?)\b"),
        Need("who uses it", "customers case studies", "customers companies teams use used by trusted", r"\bcustomers?\b|\bused by\b|\btrusted\b"))),
    Job("support operations helpdesk", "support", "uptime support response time", r"sla|support|status|service-level\S*", (
        Need("the uptime promise", "service level agreement uptime", "uptime availability SLA monthly percentage service credit", r"\d{2}(?:\.\d+)?\s?%"),
        Need("support hours and response times", "support response time hours", "support response time within hours business days priority severity", _TIME + r"|24/7"),
        Need("past outages", "outage incident history", "outage outages incident downtime disrupted degraded postmortem root cause", _event("outage|incident|downtime|disrupt|degraded")))),
)
EXAMPLE = re.compile(r"\bexamples?\b", re.I)
# A blog, a news page or the notes on a release say what held on their day; the manual and the price list say what holds now.
DATED_POST = re.compile(r"^(?:blogs?|news|press)\.|/(?:blogs?|news|newsroom|press|press-releases?|whats-new|changelog|release-?notes|releases|announcements?|events?)(?:/|$)", re.I)
MANUAL = re.compile(r"^(?:docs?|developers?|support|help|learn|trust)\.|/(?:docs?|documentation|reference|manual)(?:/|$)", re.I)
SALES_TALK = re.compile(r"/(?:customers?|customer-stories|case-stud(?:y|ies)|compare|comparisons?|alternatives|solutions|use-cases|learn|resources|webinars|ebooks)(?:/|$)|-vs-", re.I)
BY_USERS = re.compile(r"^(?:community|forums?|discuss(?:ions?)?|answers)\.|/(?:community|forums?|discussions?|answers|questions|issues|pull)/", re.I)
TOLD_BY_OTHERS = re.compile(r"\b(?:breach\w*|incidents?|outages?|lawsuits?|fines?|complaints?|rivals?|competitors?)\b", re.I)  # Facts to look for beyond the maker's own site.
_KIND = {"api", "apis", "app", "apps", "service", "services", "platform", "software", "product", "cloud", "online", "the", "for", "by"}  # Parts of a name that many products share.
_THING = re.compile(r"\s*(?:what|who|how|why|when|where|which)\b|\s*(?:an?|the)\s", re.I)  # "What is a greenhouse" is not about one company.


def job_of(role: str | None) -> Job | None:
    """The common job a role belongs to, or nothing for any other role."""
    role = (role or "").lower()
    return next((j for j in JOBS if any(re.search(rf"\b{w}", role) for w in j.names.split())), None)


def standard_needs(role: str | None, runs_code: bool = True) -> tuple[Need, ...]:
    job = job_of(role)
    return () if not job else job.needs if runs_code else job.no_code or job.needs


def is_maker(host: str, sites: list[str]) -> bool:
    """Whether a host belongs to the maker whose sites are given. Some keep their manual under another ending: docs.slack.dev beside slack.com."""
    mine, names = owner_of(host), {owner_of(s) for s in sites}
    return mine in names or bool(re.match(r"(?:docs?|developers?|api|support|help)\.", host)) and mine.split(".")[0] in {n.split(".")[0] for n in names}


def names_it(product: str, url: str, title: str, inside: bool = True) -> bool:
    """Whether the address or title of a page names the product. On its maker's own site the maker's name says nothing, so there the rest of the product's name counts."""
    host, words = (urlsplit(url).hostname or "").lower(), [w for w in terms(product) if w not in _KIND]
    words = [w for w in words if w not in host] if inside else words
    there = set(terms(f"{urlsplit(url).path} {title}")) | (set() if inside else set(re.split(r"[.-]", host)))
    return not words or any(w in there or w.rstrip("s") in there for w in words)


def is_home(role: str | None, product: str, url: str, title: str) -> bool:
    """Whether a page is the place for this job's facts about a product, judged by its address or name: /run/pricing, "Limits - Acme docs"."""
    job = job_of(role)
    if not names_it(product, url, title):
        return False
    last = re.sub(r"/index\.\w+$|\.\w{2,5}$|/$", "", urlsplit(url).path.lower()).rsplit("/", 1)[-1]
    return job is not None and re.search(rf"(?<![a-z])(?:{job.home})(?![a-z])", f"{last} | {title.lower()}") is not None


def on_a_variant(product: str, url: str, title: str) -> bool:
    """Whether a page's own title leaves the product out and names something else of it: "Encryption for Web Widgets - Acme Run", beside "Encryption for Acme Run"."""
    words = [w for w in terms(product) if w not in _KIND and w not in owner_of(urlsplit(url).hostname or "")]
    parts = re.split(r"\s[-|\u2013\u2014\u00b7]\s", title)
    return bool(words) and len(parts) > 1 and not any(w in terms(parts[0]) for w in words) and any(w in terms(" ".join(parts[1:])) for w in words) \
        and re.search(r"\b(?:for|of|in|with|on)\s+(?:the\s+)?[A-Z]", parts[0]) is not None


def source_worth(role: str | None, product: str, url: str, title: str, by_maker: bool, told_by_others: bool = False) -> float:
    """How good a source a page is for a fact about a product, whatever it says. A promise stands in the maker's price list, limits page or manual;
    a post says what held on its day, a customer story sells, and a forum is written by anyone."""
    host, path = urlsplit(url).hostname or "", urlsplit(url).path
    if not by_maker:
        return 0.2 if not names_it(product, url, title, False) else 0.8 if told_by_others else 0.4
    if told_by_others:
        return 1.0
    if BY_USERS.search(host) or BY_USERS.search(path):
        return 0.4
    if DATED_POST.search(host) or DATED_POST.search(path):
        return 0.5
    if MANUAL.search(host) or MANUAL.search(path) or is_home(role, product, url, title):
        return (1.4 if is_home(role, product, url, title) else 1.2) * (0.7 if on_a_variant(product, url, title) else 1)
    return 0.6 if SALES_TALK.search(path) else 1.0


def names_a_product(query: str) -> bool:
    return not _THING.match(query)


def maker_hosts(query: str, hits: list[Hit]) -> list[str]:
    """The websites of the company the question names, found among the search results by its name in their address: for makers that Gemini does not know."""
    hosts = [(urlsplit(h.url).hostname or "").removeprefix("www.") for h in hits]
    for word in [w for w in terms(query) if len(w) > 2]:  # The company usually comes before the product.
        votes: Counter = Counter()
        for h in hosts:
            labels = h.split(".")
            if word in labels[:-1] or word in "".join(labels[:-1]).split("-"):
                votes[owner_of(h)] += 3 if owner_of(h).split(".")[0] == word else 1
        if votes:
            owner = votes.most_common(1)[0][0]
            # aws.com and docs.aws.amazon.com: a part of a larger company may live under both names.
            under = [h for h in hosts if word in h.split(".")[:-2] and not same_owner(h, owner) and re.match(rf"(?:(?:docs?|developers?|support|help|www)\.)?{re.escape(word)}\.", h)]
            return list(dict.fromkeys(h for h in [*under, *hosts] if (h in under or same_owner(h, owner)) and not DATED_POST.search(h)))[:4] or [owner]
    return []


def siblings(product: str, urls: list[str]) -> set[str]:
    """Pages on other subjects than the product, where its maker's website has a section for it: docs.acme.com/functions/quotas when several results are in docs.acme.com/run/."""
    words = [w for w in terms(product) if w not in _KIND]
    sections, places = set(words) | {"-".join(terms(product))} | {f"{a}-{b}" for a, b in zip(words, words[1:])}, {}
    for u in urls:
        p = urlsplit(u)
        places.setdefault(p.hostname or "", []).append((u, any(x in sections - set(re.split(r"[.-]", p.hostname or "")) for x in p.path.lower().split("/"))))
    return {u for pages in places.values() if sum(inside for _, inside in pages) > 1 for u, inside in pages if not inside}


def other_edition(url: str, urls: set[str]) -> bool:
    """Whether a page is the same page for one particular version of a product, when the current one is there too: /en/enterprise-server@3.23/limits beside /en/limits."""
    p = urlsplit(url)
    parts = p.path.rstrip("/").split("/")
    return any(re.search(r"\d+\.\d+|^v\d+$|@", x) and f"{p.hostname}{'/'.join(parts[:i] + parts[i + 1:])}" in urls for i, x in enumerate(parts))


def candidates(needs: list[Need], passages: list[Slice], each: int, pool: int = 7) -> list[list[int]]:
    """For every fact the passages most likely to state it, the likeliest two first.

    After those the ones that come first on the page: they usually speak of the product's normal form, and later ones of its variants. Worked examples come last."""
    texts, titles = [s.content for s in passages], [s.title for s in passages]
    out = []
    for n in needs:
        found = [i for i in keyword_rank(f"{n.fact} {n.words}", texts, titles) if n.shown_by(texts[i])]
        plain = [i for i in found if not EXAMPLE.search(titles[i])]
        out.append(list(dict.fromkeys([*plain[:2], *sorted(plain[:pool]), *(i for i in found if EXAMPLE.search(titles[i]))]))[:each])
    return out


def guess(needs: list[Need], passages: list[Slice]) -> dict[int, list[int]]:
    """{fact: passage} judged by words and proof alone: for when Gemini gives no answer, or overlooks a plain statement."""
    return {f: [min(ps)] for f, ps in enumerate(candidates(needs, passages, 3, 3)) if ps and needs[f].proof}


def by_facts(rows: dict[int, dict[int, float]], worth, weights: tuple[float, ...] = Job.weights) -> list[tuple[int, list[int]]]:
    """Which pages to list first, each with the facts it is there for.

    First the page that states the fact needed most and as many of the others as it can, then pages that add what is still missing.
    `rows` is {page: {fact: how well it states it}}, best first, which decides between equals; `worth` is how good a source a page is for a fact."""
    left, out, missing = list(rows), [], {f for states in rows.values() for f in states}
    surest = {f: max(states.get(f, 0) for states in rows.values()) for f in missing}
    while left:
        value = lambda page: sum(weights[min(f, 3)] * well * worth(page, f) * (1 if f in missing else 0.1) for f, well in rows[page].items())
        best = max(left, key=value)
        left.remove(best)
        out.append((best, sorted(rows[best], key=lambda f: (f not in missing, f))))
        missing -= {f for f, well in rows[best].items() if well >= min(0.4, surest[f])}  # No page states it more surely than this one, or it is sure enough.
    return out
