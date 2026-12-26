"""Is the code here steadier than an earlier commit? Asks both the same questions in turn and counts which page came first.

    python bench/compare.py "Django|ACL main" --against a69ffb0 --passes 3

Uses Tavily credits and Gemini requests. The questions (bench/questions.json) are for testing only; the engine never reads them."""
import argparse, asyncio, collections, contextvars, io, json, os, re, subprocess, sys, tarfile, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = json.loads((ROOT / "bench/questions.json").read_text(encoding="utf-8"))
short = lambda u: re.sub(r"^https?://(www\.)?", "", u)[:80]


def one_pass(code: str, pattern: str) -> None:
    """Run in a process of its own, so that each version loads its own engine."""
    sys.path.insert(0, code)
    os.environ["PYTHONPATH"] = code
    from concurrent.futures import ProcessPoolExecutor
    import engine.api as api
    from engine.contracts import FindRequest
    from engine.fetch import Fetched
    from engine.roles import INDIRECT
    from engine.service import build_doc
    api.ROOT = ROOT  # An earlier commit has no .env of its own.
    now = contextvars.ContextVar("now", default=None)

    async def run() -> None:
        workers = ProcessPoolExecutor(8)
        for f in [workers.submit(build_doc, Fetched("http://x/", 200, "text/html", "<p>warm</p>")) for _ in range(16)]:
            f.result()
        e, gate = api.build_engine(workers), asyncio.Semaphore(5)  # The benchmark also asks about five at once.
        resolve = e.roles.resolve

        async def noted(q, *a, **k):
            r = await resolve(q, *a, **k)
            if now.get() is not None and INDIRECT.search(q) and not r[0]:
                now.get()["unresolved"] = True
            return r
        e.roles.resolve = noted

        async def ask(q: dict) -> dict:
            async with gate:
                rec = {"q": q["query"], "role": q["role"]}
                now.set(rec)
                started = time.monotonic()
                got = await e.find(FindRequest(contract="agent-search/1", **q))
                return rec | {"s": round(time.monotonic() - started, 1), "first": got["results"][0]["url"] if got["results"] else "-"}
        for rec in await asyncio.gather(*(ask(q) for q in QUESTIONS if re.search(pattern, q["query"], re.I))):
            print(json.dumps(rec))
        sys.stdout.flush()
        for p in list(workers._processes.values()):  # Do not wait for big pages nobody needs any more.
            p.kill()
        os._exit(0)
    asyncio.run(run())


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pattern", help="regular expression for the questions to ask")
    p.add_argument("--against", help="commit to compare with; leave out to test only the code here")
    p.add_argument("--passes", type=int, default=3)
    a = p.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as old:
        versions = {"here": str(ROOT)}
        if a.against:
            tar = subprocess.run(["git", "archive", a.against, "engine"], cwd=ROOT, capture_output=True, check=True).stdout
            tarfile.open(fileobj=io.BytesIO(tar)).extractall(old, filter="data")
            versions = {a.against[:9]: old, "here": str(ROOT)}
        seen = {name: [] for name in versions}
        for _ in range(a.passes):
            for name, code in versions.items():
                try:
                    out = subprocess.run([sys.executable, __file__, "--child", code, a.pattern], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=150).stdout
                    seen[name] += [json.loads(line) for line in out.decode("utf-8").splitlines()]
                except subprocess.TimeoutExpired:
                    print(f"{name}: a pass took over 150 s and was dropped")
    for q, role in dict.fromkeys((r["q"], r["role"]) for rs in seen.values() for r in rs):
        print(f"\n{q}" + (f" | {role}" if role else ""))
        for name, rs in seen.items():
            rs = [r for r in rs if (r["q"], r["role"]) == (q, role)]
            print(f"  {name:9}", "; ".join(f"{n}x {u}" for u, n in collections.Counter(short(r["first"]) for r in rs).most_common()))
    print()
    for name, rs in seen.items():
        if rs:
            print(f"{name:9} {len(rs)} finds, median {sorted(r['s'] for r in rs)[len(rs) // 2]} s, Gemini did not work out what was meant in {sum(r.get('unresolved', False) for r in rs)}")


if __name__ == "__main__":
    one_pass(*sys.argv[2:4]) if sys.argv[1:2] == ["--child"] else main()
