"""Try one find (and the top page's first slice) against the live engine code, without the benchmark.
python bench/dev.py "query" [--role R] [--site SEARCH_URL]"""
import argparse, asyncio, logging, sys, time
sys.path.insert(0, "."); sys.stdout.reconfigure(encoding="utf-8")
from engine.api import build_engine
from engine.contracts import FindRequest, InspectRequest, OpenRequest

async def main():
    p = argparse.ArgumentParser(); p.add_argument("query"); p.add_argument("--role", action="append"); p.add_argument("--site"); p.add_argument("--top", type=int, default=2)
    a = p.parse_args(); logging.basicConfig(level=logging.WARNING)
    from concurrent.futures import ProcessPoolExecutor; pool = ProcessPoolExecutor(3); [f.result() for f in [pool.submit(pow, 2, 2) for _ in range(6)]]; e = build_engine(pool); await e.llm.warm_up(); print("speeds", {k: round(v, 1) for k, v in e.llm.speed.items()})
    C = {"contract": "agent-search/1"}
    for role in a.role or [None]:
        t = time.time(); r = await e.find(FindRequest(**C, query=a.query, role=role, source={"search_url": a.site} if a.site else None))
        print(f"\n##### {role} {time.time()-t:.1f}s searches={e.roles.cache.get((a.query.lower(), (role or '').lower()))}")
        for x in r["results"][:6]: print(" -", x["url"][:110], "|", x["title"][:50], x["date"], x["trust"], "|", x["why"][:140])
        for x in r["results"][:a.top]:
            try:
                t = time.time(); i = await e.inspect(InspectRequest(**C, url=x["url"], query=a.query)); s = i["outline"][0]
                o = await e.open(OpenRequest(**C, url=x["url"], slice_id=s["slice_id"])); print(f"   >> {time.time()-t:.1f}s {x['url'][-50:]} [{s['tokens']}] {o['content'][:900]!r} {[w['code'] for w in o['warnings']]}")
            except Exception as err: print("   >>", x["url"], repr(err), getattr(err, "message", ""))
if __name__ == "__main__": asyncio.run(main())
