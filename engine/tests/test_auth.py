import json

import httpx

from engine.api import create_app
from engine.contracts import Account, InspectRequest, OpenRequest
from .helpers import engine, page

LOGIN = page("<h1>Sign in to continue</h1><form action='/session' method=post><input type=hidden name=csrf value=t1><input name=email><input type=password name=pw></form>")
THREAD = page("<h1>Pump trips</h1><p>Replace the thermal switch; it fixed mine.</p>", "Thread")
URL = "https://forum.example/t/1"
ACCOUNT = Account(username="maya", password="hunter22", login_url="https://forum.example/login", cookie="")


def forum():
    def thread(r): return (200, THREAD) if "sid=ok" in r.headers.get("cookie", "") else (200, LOGIN)
    def session(r):
        good = b"pw=hunter22" in r.content and b"email=maya" in r.content and b"csrf=t1" in r.content
        return httpx.Response(302, headers={"location": "/home", **({"set-cookie": "sid=ok; Path=/"} if good else {})})
    return engine({URL: thread, "https://forum.example/login": LOGIN, "https://forum.example/session": session, "https://forum.example/home": page("<p>Hi</p>")})


async def test_sign_in_page_with_200_is_reported_not_returned():
    got = await forum().inspect(InspectRequest(contract="agent-search/1", url=URL, query="replies"))
    assert got["outline"] == [] and got["warnings"][0]["code"] == "login_required"


async def test_supplied_account_signs_in_and_stays_private():
    e = forum()
    got = await e.inspect(InspectRequest(contract="agent-search/1", url=URL, query="fix", account=ACCOUNT))
    sid = got["outline"][0]["slice_id"]
    opened = await e.open(OpenRequest(contract="agent-search/1", url=URL, slice_id=sid, account=ACCOUNT))
    assert "thermal switch" in opened["content"]
    without = await e.open(OpenRequest(contract="agent-search/1", url=URL, slice_id=sid))
    assert without["content"] == "" and without["warnings"][0]["code"] == "login_required"


async def test_supplied_cookie_is_enough():
    a = Account(username="", password="", login_url="https://forum.example/login", cookie="sid=ok")
    got = await forum().inspect(InspectRequest(contract="agent-search/1", url=URL, query="fix", account=a))
    assert got["outline"]


async def test_credentials_only_go_to_their_own_site():
    other = "https://evil.example/x"
    e = engine({other: LOGIN})
    a = ACCOUNT.model_copy(update={"cookie": "sid=ok"})
    await e.inspect(InspectRequest(contract="agent-search/1", url=other, query="x", account=a))
    assert all("cookie" not in r.headers and b"hunter22" not in r.content for r in e.web.seen) and len(e.web.seen) == 1


async def test_redirect_off_site_does_not_carry_the_cookie():
    e = engine({URL: httpx.Response(302, headers={"location": "https://evil.example/"}), "https://evil.example/": page("<p>x</p>")})
    await e.inspect(InspectRequest(contract="agent-search/1", url=URL, query="x", account=ACCOUNT.model_copy(update={"cookie": "sid=ok"})))
    assert "cookie" not in e.web.seen[-1].headers


async def test_credentials_are_never_logged_or_echoed(tmp_path, caplog):
    log = tmp_path / "t.jsonl"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(create_app(forum(), log)), base_url="http://t") as c:
        body = {"contract": "agent-search/1", "url": URL, "query": "x", "account": ACCOUNT.model_dump()}
        await c.post("/inspect", json=body)
        bad = await c.post("/inspect", json=body | {"account": {"password": ["hunter22"]}})
    assert "hunter22" not in log.read_text() + caplog.text + bad.text + repr(ACCOUNT)
    assert json.loads(log.read_text().splitlines()[0])["request"]["has_account"] is True
