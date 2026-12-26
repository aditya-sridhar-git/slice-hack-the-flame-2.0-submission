"""Fetch pages safely, with optional sign-in using an account supplied for that site."""
from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import re
import socket
import threading
import time
from dataclasses import dataclass
from http.cookiejar import CookieJar, DefaultCookiePolicy
from urllib.parse import urljoin, urlsplit

from html import unescape

import httpx
import pypdfium2
from selectolax.lexbor import LexborHTMLParser

from .contracts import Account, EngineError

MAX_BYTES = 12_000_000
UA = "Mozilla/5.0 (compatible; SliceSearch/0.1; agent search engine)"
TEXTUAL = ("text/", "application/xhtml", "application/xml", "application/json", "application/ld+json", "+xml", "+json", "application/pdf")


@dataclass
class Fetched:
    url: str
    status: int
    content_type: str
    text: str
    partial: bool = False
    ms: int = 0


_pdf_lock = threading.Lock()  # The PDF library is not safe to use from two threads.


def pdf_text(data: bytes) -> str:
    """Text of a PDF with line breaks inside sentences, and words split across lines, joined again."""
    pages = []
    with _pdf_lock:
        try:
            doc = pypdfium2.PdfDocument(data)
        except pypdfium2.PdfiumError:
            raise EngineError("unsupported", "This PDF could not be read.") from None
        for i in range(min(len(doc), 400)):
            pages.append(doc[i].get_textpage().get_text_bounded())
        doc.close()
    text = "\n".join(pages).replace("\r", "").replace("\ufffe", "-\n")
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)
    out: list[str] = []
    for line in (l.strip() for l in text.split("\n")):
        if re.fullmatch(r"-?\s*\d{1,4}\s*-?", line):  # Page numbers.
            continue
        if out and line and out[-1] and not re.search(r"[.!?:;]$", out[-1]) and len(out[-1]) > 45:
            out[-1] += " " + line
        else:
            out.append(line)
    return "\n".join(out)


def forwards_to(url: str, html: str) -> str | None:
    """Where a stub page sends its visitors with a refresh tag ("Click here to be redirected"), if it stays on the same host."""
    if len(html) > 4000 or not (tag := re.search(r"<meta\b[^>]*http-equiv=[\"']?refresh\b[^>]*>", html, re.I)):
        return None
    to = re.search(r"content=[\"']?\s*([0-5])(?:\.\d+)?\s*[;,]\s*url=\s*[\"']?([^\"'>\s]+)", tag[0], re.I)
    onward = urljoin(url, unescape(to[2])).split("#")[0] if to else None
    return onward if onward and onward != url and urlsplit(onward).hostname == urlsplit(url).hostname else None


async def resolve(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return [i[4][0] for i in infos]


class Fetcher:
    def __init__(self, client: httpx.AsyncClient | None = None, resolver=resolve, contact: str = ""):
        self.client = client or httpx.AsyncClient(
            headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "en"},
            limits=httpx.Limits(max_connections=150, max_keepalive_connections=60), follow_redirects=False)
        # The shared client must never remember cookies, or one sign-in would leak into other requests.
        self.client.cookies = CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))
        self.resolver = resolver
        self.workers = None  # Set by the engine: PDFs are then read in other processes, several at a time.
        self._safe: dict[str, float] = {}
        # Wikipedia asks robots for a contact. Only there: sec.gov refuses this same name.
        self._named = f"SliceSearchBot/0.1 ({contact}) httpx/{httpx.__version__}" if contact else ""
        self._polite = asyncio.Semaphore(8)  # Wikipedia's robot policy: fewer than 10 requests at once.

    async def check(self, url: str) -> None:
        """Refuse anything that is not a public web address."""
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise EngineError("unsupported", "Only http and https URLs can be read.")
        host = parts.hostname
        if self._safe.get(host, 0) > time.monotonic():
            return
        try:
            addresses = await self.resolver(host)
        except OSError:
            raise EngineError("not_found", "That site's address could not be found.") from None
        for a in addresses:
            if not ipaddress.ip_address(a.split("%")[0]).is_global:
                raise EngineError("blocked", "That address is private or local, so it was not opened.")
        self._safe[host] = time.monotonic() + 60

    async def _send(self, method: str, url: str, cookies: httpx.Cookies, deadline: float, headers=None, data=None, allowed_host=None) -> Fetched:
        started = time.monotonic()
        for _ in range(8):
            await self.check(url)
            host = urlsplit(url).hostname
            own = allowed_host is None or host == allowed_host
            left = deadline - time.monotonic()
            if left <= 0:
                raise EngineError("internal", "The page took too long to load.")
            request = self.client.build_request(method, url, headers=headers if own else None, data=data if own else None,
                                                timeout=max(0.2, min(left, 15)))
            if self._named and (host or "").endswith(".wikipedia.org"):
                request.headers["User-Agent"] = self._named
            if own and allowed_host:
                cookies.set_cookie_header(request)
            try:
                async with asyncio.timeout(left), self._polite if (host or "").endswith(".wikipedia.org") else contextlib.nullcontext():
                    r = await self.client.send(request, stream=True)
                    try:
                        if own and allowed_host:
                            cookies.extract_cookies(r)
                        if r.status_code in (301, 302, 303, 307, 308) and "location" in r.headers:
                            url = urljoin(url, r.headers["location"])
                            if r.status_code in (301, 302, 303):
                                method, data = "GET", None
                            continue
                        ctype = r.headers.get("content-type", "text/html").lower()
                        if not any(t in ctype for t in TEXTUAL):
                            raise EngineError("unsupported", f"This is not a text page ({ctype.split(';')[0]}).")
                        body, partial = bytearray(), False
                        try:
                            async for chunk in r.aiter_bytes():
                                body += chunk
                                if len(body) > MAX_BYTES:
                                    partial = True
                                    break
                        except httpx.HTTPError:
                            if not body:
                                raise
                            partial = True
                        if "application/pdf" in ctype or body[:5] == b"%PDF-":
                            text = await asyncio.get_running_loop().run_in_executor(self.workers, pdf_text, bytes(body))
                            return Fetched(url, r.status_code, "application/pdf", text, partial, round((time.monotonic() - started) * 1000))
                        text = bytes(body[:MAX_BYTES]).decode(r.charset_encoding or "utf-8", "replace")
                        if method == "GET" and allowed_host is None and r.status_code == 200 and (onward := forwards_to(url, text)):
                            url = onward  # Checked like any other address at the start of the loop.
                            continue
                        return Fetched(url, r.status_code, ctype, text, partial, round((time.monotonic() - started) * 1000))
                    finally:
                        await r.aclose()
            except TimeoutError:
                raise EngineError("internal", "The page took too long to load.") from None
            except httpx.HTTPError as e:
                raise EngineError("internal", f"The page could not be loaded ({type(e).__name__}).") from None
        raise EngineError("internal", "The page redirected too many times.")

    async def get(self, url: str, seconds: float = 8, account: Account | None = None, is_wall=None) -> Fetched:
        deadline = time.monotonic() + seconds
        host = urlsplit(url).hostname
        login_host = urlsplit(account.login_url).hostname if account and account.login_url else host
        if not account or login_host != host:  # Credentials only ever go to the site they belong to.
            return await self._send("GET", url, httpx.Cookies(), deadline)
        jar = httpx.Cookies()
        headers = {"Cookie": account.cookie} if account.cookie else None
        page = await self._send("GET", url, jar, deadline, headers=headers, allowed_host=host)
        if is_wall is None or not is_wall(page) or not (account.login_url and account.username):
            return page
        await self._login(account, jar, deadline, host)
        return await self._send("GET", url, jar, deadline, allowed_host=host)

    async def _login(self, account: Account, jar: httpx.Cookies, deadline: float, host: str) -> None:
        try:
            form_page = await self._send("GET", account.login_url, jar, deadline, allowed_host=host)
            tree = LexborHTMLParser(form_page.text)
            base = form_page.url
        except EngineError:  # Some login addresses only accept POST.
            tree, base = LexborHTMLParser(""), account.login_url
        action, data = account.login_url, {"username": account.username, "password": account.password}
        for form in tree.css("form"):
            if not form.css_first("input[type=password]"):
                continue
            data = {}
            for i in form.css("input[name]"):
                a = i.attributes
                kind, name = (a.get("type") or "text").lower(), a["name"]
                if kind == "password":
                    data[name] = account.password
                elif kind in ("text", "email", "tel") and account.username not in data.values():
                    data[name] = account.username
                elif kind == "hidden" or (kind == "checkbox" and "checked" in a):
                    data[name] = a.get("value") or ""
            action = urljoin(base, form.attributes.get("action") or base)
            break
        if urlsplit(action).hostname != host:
            return
        await self._send("POST", action, jar, deadline, data=data, allowed_host=host)
