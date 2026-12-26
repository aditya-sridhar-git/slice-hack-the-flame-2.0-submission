"""Replay the open-web finds of a practice trace all at once, without using a run: python bench/rush.py TRACE.jsonl"""
import asyncio, json, sys, time
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, "."); sys.stdout.reconfigure(encoding="utf-8")
import logging; logging.basicConfig(level=logging.WARNING); logging.getLogger("engine").setLevel(logging.INFO)
from engine.api import build_engine
from engine.contracts import FindRequest, InspectRequest, OpenRequest

async def one(e, q, role):
    t = time.monotonic(); r = (await e.find(FindRequest(contract="agent-search/1", query=q, role=role)))["results"]; took = time.monotonic() - t
    out = [f"\n{took:4.1f}s {role or ''} | {q[:80]}"] + [f"  - {x['url'][:100]} | {x['why'][:60]}" for x in r[:3]]
    if r:
        try:
            o = (await e.inspect(InspectRequest(contract="agent-search/1", url=r[0]["url"], query=q)))["outline"][0]
            c = (await e.open(OpenRequest(contract="agent-search/1", url=r[0]["url"], slice_id=o["slice_id"])))["content"]
            out.append(f"  >> [{o['tokens']}] {o['title'][:120]} || {' '.join(c.split())[-330:]}")
        except Exception as x: out.append(f"  >> {x!r}"[:200])
    return "\n".join(out)

async def main():
    rows = [json.loads(l)["request"] | {"p": json.loads(l)["path"]} for l in open(sys.argv[1], encoding="utf-8")]
    pool = ProcessPoolExecutor(8); [f.result() for f in [pool.submit(pow, 2, 2) for _ in range(16)]]
    e = build_engine(pool); await e.prepare()
    print(*await asyncio.gather(*(one(e, r["query"], r.get("role")) for r in rows if r["p"] == "/find" and not r.get("source"))), sep="\n")

if __name__ == "__main__":
    asyncio.run(main())
