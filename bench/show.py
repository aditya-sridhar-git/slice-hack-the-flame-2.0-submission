"""Print a trace file compactly: python bench/show.py FILE [max chars]"""
import json, sys
sys.stdout.reconfigure(encoding="utf-8")
n = int(sys.argv[2]) if len(sys.argv) > 2 else 700
for line in open(sys.argv[1], encoding="utf-8"):
    d = json.loads(line)
    q = {k: v for k, v in d["request"].items() if v not in (None, False) and k != "contract"}
    print(f"\n### {d['at']} {d['path']} {d['ms']}ms {json.dumps(q, ensure_ascii=False)}")
    r = d["reply"]
    if "results" in r:
        for x in r["results"]: print("  -", x["url"], "|", x["title"][:70], "|", x["date"], x["trust"], "|", x["why"][:110])
    elif "outline" in r:
        for s in r["outline"][:8]: print("  *", s["slice_id"], s["kind"], s["tokens"], s["title"][:110])
        print("  warnings", r["warnings"])
    else: print("  ", json.dumps(r, ensure_ascii=False)[:n])
    for t in d["trace"]: print("  site:", t["site_search"], t["status"], t["type"], t["body"][:n])
print("\nGemini requests in this run:", d.get("gemini", "not recorded"))
