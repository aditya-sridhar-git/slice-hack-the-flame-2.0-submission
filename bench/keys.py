"""Which Gemini keys and models in .env still answer. Prints no keys. Start at the Nth key with: python bench/keys.py N"""
import httpx,re,time,collections,concurrent.futures as c
from dotenv import dotenv_values
env={k.strip():(v or '').strip() for k,v in dotenv_values('.env').items()}
keys=[v for k,v in sorted(env.items()) if re.match(r'GEMINI_API_KEY',k) and v]
models=[m.strip() for m in next((v for k,v in env.items() if 'GEMINI' in k and 'MODEL' in k),'').split(',') if m.strip()]
B='https://generativelanguage.googleapis.com/v1beta/models/'
def go(a):
    i,m=a; t=time.time()
    try:
        r=httpx.post(f'{B}{m}:embedContent' if 'embedding' in m else f'{B}{m}:generateContent',headers={'x-goog-api-key':keys[i]},timeout=12,json={'content':{'parts':[{'text':'ok'}]}} if 'embedding' in m else {'contents':[{'parts':[{'text':'Reply with the word ok.'}]}]})
        q=re.findall(r'"quotaId": "([^"]+)"',r.text); s='ok' if r.status_code==200 else f"{r.status_code}{' day limit' if any('PerDay' in x for x in q) else ' minute limit' if q else ''}"
    except Exception as e: s=type(e).__name__
    return m,i,s,time.time()-t
import sys
if len(sys.argv)>1: keys=keys[int(sys.argv[1]):]
print(len(keys),'keys;',len(models),'models')
D=collections.defaultdict(list)
with c.ThreadPoolExecutor(6) as p:
    for m,i,s,t in p.map(go,[(i,m) for m in [*models,'gemini-embedding-001'] for i in range(len(keys))]): D[m].append((s,t))
for m,v in D.items():
    ok=[t for s,t in v if s=='ok']; print(f"{m:32} works on {len(ok)}/{len(v)}",f"median {sorted(ok)[len(ok)//2]:.1f}s" if ok else '',dict(collections.Counter(s for s,_ in v if s!='ok')) or '')
