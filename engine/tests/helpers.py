import httpx

from engine.fetch import Fetcher
from engine.llm import LLMUnavailable
from engine.search import Hit
from engine.service import Engine

LONG = "This filler sentence takes up space. " * 28


def page(body, title="Page", head=""):
    return f"<!doctype html><html><head><title>{title}</title>{head}</head><body>{body}</body></html>"


async def public(_host):
    return ["93.184.216.34"]


class Web:
    """A fake internet: url -> html, (status, body), httpx.Response or callable(request)."""
    def __init__(self, pages):
        self.pages, self.seen = pages, []

    def __call__(self, request):
        self.seen.append(request)
        got = self.pages.get(str(request.url), self.pages.get(str(request.url).split("?")[0], (404, "missing")))
        if callable(got):
            got = got(request)
        if isinstance(got, httpx.Response):
            return got
        status, body = got if isinstance(got, tuple) else (200, got)
        return httpx.Response(status, text=body, headers={"content-type": "text/html; charset=utf-8"})


class FakeTavily:
    def __init__(self, answers=None):
        self.answers, self.queries, self.ages, self.extracted = answers or {}, [], [], []

    async def search(self, query, max_age_days, seconds):
        self.queries.append(query); self.ages.append(max_age_days)
        found = self.answers(query) if callable(self.answers) else self.answers.get(query, self.answers.get("*", []))
        return [h if isinstance(h, Hit) else Hit(h, h) for h in found]

    async def extract(self, url, seconds):
        self.extracted.append(url)
        return ""


class FakeLLM:
    """No vectors unless given; answers JSON prompts with `reply(prompt)`."""
    def __init__(self, reply=None, vector=None):
        self.reply, self.vector, self.calls, self.shared = reply, vector, 0, []

    async def json(self, prompt, schema, seconds, share=""):
        self.calls += 1
        self.shared.append(share)
        if self.reply is None:
            raise LLMUnavailable("off")
        return self.reply(prompt)

    async def embed(self, texts, kinds, seconds):
        if self.vector is None:
            raise LLMUnavailable("off")
        return [self.vector(t) for t in texts]


def engine(pages, answers=None, llm=None):
    web = Web(pages)
    e = Engine(Fetcher(httpx.AsyncClient(transport=httpx.MockTransport(web)), public), FakeTavily(answers), llm)
    e.web = web
    return e
