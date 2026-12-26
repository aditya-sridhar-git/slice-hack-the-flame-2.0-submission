"""Print the graded result of a practice log: python bench/result.py LOG.txt"""
import re, sys, httpx
text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
run, key = re.search(r"Resume handle \(keep private\): ([\w-]+)\.([\w-]+)", text).groups()
r = httpx.get(f"https://bench.hack.produck.dev/v1/runs/{run}", headers={"Authorization": f"Bearer {key}"}, timeout=20).json()["result"]
print("SOLVED", r["solved"], "/", r["total"], "median tokens", r["medianTokens"])
for t in r["tasks"]: print(" ", t["id"], "PASS" if t["grade"]["solved"] else "fail", t["grade"]["reason"], t["grade"]["replyTokens"])
