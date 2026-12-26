"""Replay a practice trace with its real timing, without using a run: python bench/replay.py TRACE.jsonl [LAST_SECOND]

Every find and inspect is sent at the moment the benchmark sent it. Prints how long each took and what came first."""
import asyncio, json, logging, os, sys, time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
sys.path.insert(0, "."); sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.WARNING); logging.getLogger("engine").setLevel(logging.INFO)

async def main():
    from engine import api
    from engine.contracts import FindRequest, InspectRequest
    e = api.make_engine() if hasattr(api, "make_engine") else api.build_engine(ProcessPoolExecutor(max(2, min(8, (os.cpu_count() or 4) // 2))))  # As many as the server uses.
    await e.prepare()
    from engine.api import build_doc, Fetched
    rows = []
    for l in open(sys.argv[1], encoding="utf-8"):
        r = json.loads(l)
        if r["path"] != "/open" and not r["request"].get("account"):
            rows.append(((datetime.strptime(r["at"], "%H:%M:%S") - datetime(1900, 1, 1)).total_seconds() - r["ms"] / 1000, r))
    first = min(t for t, _ in rows); last = float(sys.argv[2]) if len(sys.argv) > 2 else 999
    t0 = time.monotonic(); out = []
    async def one(at, r):
        await asyncio.sleep(at); s = time.monotonic(); q = r["request"]
        try:
            async with asyncio.timeout(20):
                a = await (e.find(FindRequest(**q)) if r["path"] == "/find" else e.inspect(InspectRequest(**q)))
            got = " ; ".join(x["url"][-48:] for x in a["results"][:2]) if "results" in a else (a["outline"][0]["title"][:70] + f" [{a['outline'][0]['tokens']}]" if a["outline"] else "empty")
        except Exception as x: got = f"ERROR {type(x).__name__} {str(x)[:60]}"
        out.append((at, r["path"], r["ms"] / 1000, time.monotonic() - s, (q.get("role") or "")[:18], q.get("query", "")[:34], got))
    await asyncio.gather(*(one(t - first, r) for t, r in rows if t - first <= last))
    print(" sent  path      run   now")
    for a, p, was, now, role, q, got in sorted(out): print(f"{a:5.0f}  {p:8} {was:5.1f} {now:5.1f}  {role} {q} => {got}")
    for p in ("/find", "/inspect"):
        ts = sorted(o[3] for o in out if o[1] == p); print(p, "median %.1f slowest %.1f errors %d" % (ts[len(ts)//2], ts[-1], sum(o[1] == p and o[6].startswith("ERROR") for o in out)))

if __name__ == "__main__": asyncio.run(main())
