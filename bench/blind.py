"""Second blind check, grouped by the kind of blocker. None of these are benchmark tasks: python bench/blind.py

Report only. Never tune the engine to one of these questions; fix a cause that would help any question like it."""
import asyncio, logging, os, re, sys, time
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, "."); sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.WARNING); logging.getLogger("engine").setLevel(logging.INFO)

SEC, LAW = r"sec\.gov", r"case\.law|supremecourt|justia|cornell|loc\.gov|courtlistener|casetext|uscourts"
CASES = [  # blocker, query, role, good source, facts that must all be in the first passage
    ("1 figure", "Microsoft FY2021 Form 10-K consolidated balance sheets total assets June 30, 2021", None, SEC, [r"333,779"]),
    ("1 figure", "Nike FY2022 Form 10-K consolidated balance sheets total assets May 31, 2022", None, SEC, [r"40,321"]),
    ("1 figure", "Coca-Cola 2020 Form 10-K consolidated balance sheets total assets December 31, 2020", None, SEC, [r"87,296"]),
    ("7 table", "Target Corporation FY2021 Form 10-K inventory and total current assets January 29, 2022 and January 30, 2021", None, SEC, [r"13,902", r"10,653", r"21,573"]),
    ("7 table", "Lowe's Form 10-K merchandise inventory and total current assets January 28, 2022 and January 29, 2021", None, SEC, [r"17,605", r"16,193", r"20,060"]),
    ("2 claim", "Gideon v. Wainwright, 372 U.S. 335 (1963) indigent defendant right to appointed counsel fundamental to a fair trial", None, LAW, [r"(?i)fair trial", r"(?i)counsel"]),
    ("2 claim", "KSR International Co. v. Teleflex Inc., 550 U.S. 398 (2007) is the teaching, suggestion, motivation test a rigid rule", None, LAW, [r"(?i)rigid"]),
    ("2 claim", "In re Seagate Technology, LLC, 497 F.3d 1360 (Fed. Cir. 2007) (en banc) willful infringement standard affirmative duty of due care", None, LAW, [r"(?i)objective(?:ly)? reckless|objectively high"]),
    ("5 newest", "PostgreSQL release date of the newest major version as of December 31, 2024", None, r"postgresql\.org", [r"2024-09-26|September 26,? 2024|26(?:th)? September 2024"]),
    ("5 newest", "Ubuntu LTS release before 24.04 release date official release notes", None, r"ubuntu\.com|canonical", [r"22\.04"]),
    ("5 newest", "Python 3.13 final release date", None, r"python\.org", [r"(?i)october 7,? 2024|7 october 2024|2024-10-07|Oct\.? 7, 2024"]),
    ("9 role", "Stripe", "finance", r"stripe\.com", [r"2\.9%|\bfees?\b|pric"]),
    ("9 role", "Stripe", "security", r"stripe\.com", [r"(?i)PCI|encrypt"]),
    ("9 role", "what is a greenhouse", "commercial tomato grower", r".", [r"(?i)tomato|crop|yield"]),
    ("9 role", "what is a greenhouse", "primary school teacher", r".", [r"(?i)school|student|children|classroom|kids"]),
    ("10 chain", "birth year of the surveyor Mount Everest is named after", None, r".", [r"1790"]),
    ("10 chain", "year the university attended by the inventor of the World Wide Web was founded, Queen's College Oxford", None, r".", [r"1341"]),
    ("10 chain", "namesake of the longest river in Tasmania or the strait that separates Tasmania from the mainland, birth year of George Bass", None, r".", [r"1771"]),
]


async def one(e, kind, query, role, source, facts):
    from engine.contracts import FindRequest, InspectRequest, OpenRequest
    C = "agent-search/1"; t = time.monotonic(); note, tokens = "", 0
    try:
        got = (await asyncio.wait_for(e.find(FindRequest(contract=C, query=query, role=role)), 20))["results"][:3]
    except Exception as x:
        return kind, 0, time.monotonic() - t, 0, query, f"find: {type(x).__name__}"
    took = time.monotonic() - t; ok = 0
    for place, r in enumerate(got, 1):
        try:
            o = (await asyncio.wait_for(e.inspect(InspectRequest(contract=C, url=r["url"], query=query)), 20))["outline"]
            text = (await e.open(OpenRequest(contract=C, url=r["url"], slice_id=o[0]["slice_id"])))["content"] if o else ""
        except Exception as x:
            note += f" [{place}:{type(x).__name__}]"; continue
        lost = [f for f in facts if not re.search(f, text)]
        if re.search(source, r["url"]) and not lost:
            ok, tokens = place, o[0]["tokens"]; break
        note += f" [{place}: {'other source' if not re.search(source, r['url']) else 'lacks ' + str(lost)[:60]}]"
    return kind, ok, took, tokens, query, (got[0]["url"][:80] if got else "no results") + note


async def main():
    from engine.api import build_engine
    pool = ProcessPoolExecutor(max(2, min(8, (os.cpu_count() or 4) // 2))); [f.result() for f in [pool.submit(pow, 2, 2) for _ in range(16)]]
    e = build_engine(pool); await e.prepare()
    rows = await asyncio.gather(*(one(e, *c) for c in CASES))
    for kind, ok, took, tokens, q, note in rows:
        print(f"{'FIRST' if ok == 1 else f'in top {ok}' if ok else 'MISS':9} {took:5.1f}s {tokens:4} {kind:9} {q[:48]:48} {note}")
    print("first", sum(r[1] == 1 for r in rows), "| top three", sum(r[1] > 0 for r in rows), "of", len(rows), "| slowest find %.1fs" % max(r[2] for r in rows))

if __name__ == "__main__":
    asyncio.run(main())
