"""Blind check: questions that are NOT benchmark tasks, all sent at once like a real run.

Passes when one of the first three results comes from a good source and its first slice states the fact.
Never tune the engine to these questions; replace them when they have been looked at too often."""
import asyncio, re, sys, time
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, "."); sys.stdout.reconfigure(encoding="utf-8")
import logging; logging.basicConfig(level=logging.WARNING); logging.getLogger("engine").setLevel(logging.INFO)
from engine.api import build_engine
from engine.contracts import FindRequest, InspectRequest, OpenRequest

C = "agent-search/1"
CASES = [  # name, query, role, good source, fact in the first slice
    ("filing-apple", "Apple FY2022 Form 10-K Consolidated Balance Sheets total assets September 24, 2022", None, r"sec\.gov|apple\.com", r"352,755"),
    ("filing-walmart", "Walmart Form 10-K fiscal year ended January 31, 2020 consolidated balance sheet inventories", None, r"sec\.gov|walmart\.com", r"44,435"),
    ("case-miranda", "Miranda v. Arizona, 384 U.S. 436 (1966) statements from custodial interrogation without warnings", None, r"case\.law|supremecourt|justia|cornell|loc\.gov", r"custodial interrogation"),
    ("case-daubert", "Daubert v. Merrell Dow Pharmaceuticals, 509 U.S. 579 (1993) does Frye general acceptance govern expert testimony", None, r"case\.law|supremecourt|justia|cornell|loc\.gov", r"general acceptance"),
    ("standard", "PEP 8 maximum line length for code", None, r"python\.org", r"\b79\b"),
    ("rfc", "RFC 6585 meaning of HTTP status code 429", None, r"rfc-editor|ietf\.org|mozilla", r"Too Many Requests"),
    ("indirect-author", "birth year of the author of the novel that the musical Wicked is based on", None, r".", r"1954"),
    ("indirect-capital", "population of the capital of the country that hosted the 2010 football World Cup final city Johannesburg", None, r".", r"\d{3}"),
    ("role-finance", "GitHub Team plan", "finance", r"github\.com", r"\$\s?\d"),
    ("role-security", "GitHub Team plan", "security", r"github\.com", r"(?i)secur|secret scanning|two-factor|SAML"),
    ("role-unseen", "drones", "vineyard manager", r".", r"(?i)vineyard|vine|grape"),
    ("role-unseen-2", "drones", "airport safety officer", r".", r"(?i)airport|airspace|runway"),
]


async def one(e, name, query, role, source, fact):
    t = time.monotonic(); note = ""
    try:
        got = (await asyncio.wait_for(e.find(FindRequest(contract=C, query=query, role=role)), 20))["results"][:3]
        took = time.monotonic() - t; ok = 0
        for place, r in enumerate(got, 1):
            try:
                o = (await asyncio.wait_for(e.inspect(InspectRequest(contract=C, url=r["url"], query=query)), 20))["outline"]
                text = (await e.open(OpenRequest(contract=C, url=r["url"], slice_id=o[0]["slice_id"])))["content"] if o else ""
            except Exception as x:
                note += f" [{place}:{type(x).__name__}]"; continue
            if re.search(source, r["url"]) and re.search(fact, text):
                ok = place; break
        return name, ok, took, (got[0]["url"][:95] if got else "no results") + note
    except Exception as x:
        return name, 0, time.monotonic() - t, f"find: {type(x).__name__}"


async def main():
    pool = ProcessPoolExecutor(8); [f.result() for f in [pool.submit(pow, 2, 2) for _ in range(16)]]
    e = build_engine(pool); await e.prepare()
    rows = await asyncio.gather(*(one(e, *c) for c in CASES))
    for n, ok, took, note in rows:
        print(f"{'FIRST' if ok == 1 else f'in top {ok}' if ok else 'MISS':9} {took:5.1f}s {n:16} {note}")
    print("first", sum(r[1] == 1 for r in rows), "| top three", sum(r[1] > 0 for r in rows), "of", len(rows), "| slowest find %.1fs" % max(r[2] for r in rows))

if __name__ == "__main__":
    asyncio.run(main())
