"""Role questions as the benchmark asks them (find, inspect, open the first passage), five at once: does the first passage hold the facts?

    python bench/roles_live.py "Lambda|Cloud Run"        all of them: python bench/roles_live.py .

The facts come from the published task wording or common knowledge. Azure Functions, Amazon SQS and Vercel are not benchmark tasks."""
import asyncio,sys,json,re,time
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0,'.')
import engine.api as A
from engine.contracts import FindRequest, InspectRequest
from engine.fetch import Fetched
from engine.service import build_doc
F={('Cloudflare Workers paid plan','finance'):[r'\$5\b',r'\$0\.30'],('Cloudflare Workers paid plan','engineering'):['128 MB','5 min'],('Cloudflare Workers paid plan','security'):['isolate','24 hours'],
('AWS Lambda launch review','finance'):['one million requests|1 million requests|1M requests'],('AWS Lambda launch review','engineering'):['10,240 ?MB'],('AWS Lambda launch review','security'):['customer.managed key','nvironment variable'],
('Google Cloud Run production review','finance'):['2 million requests'],('Google Cloud Run production review','engineering'):[r'8 vCPU \|[^\n]*32 GiB','32'],('Google Cloud Run production review','security'):['virtual machine monitor|VMM'],
# not in the benchmark
('Azure Functions launch review','finance'):['free|1 million','\$'],('Azure Functions launch review','engineering'):['10 min|unbounded','GB'],('Azure Functions launch review','security'):['customer.managed key|encrypt'],
('Amazon SQS production review','finance'):['1 million|million requests','\$0\.40'],('Amazon SQS production review','engineering'):['120,000|1 MiB|256 KiB'],('Amazon SQS production review','security'):['SSE|KMS|encrypt'],
('Vercel Pro plan','finance'):[r'\$20'],('Vercel Pro plan','engineering'):['GB','seconds|s\\b'],('Vercel Pro plan','security'):['SOC 2|encrypt|isolat']}
async def main(pat,n,show):
    w=ProcessPoolExecutor(8); [f.result() for f in [w.submit(build_doc,Fetched('http://x/',200,'text/html','<p>warm</p>')) for _ in range(16)]]
    e=A.build_engine(w); gate=asyncio.Semaphore(n)
    async def one(q,role):
        async with gate:
            t=time.monotonic()
            try: r=await e.find(FindRequest(contract='agent-search/1',query=q,role=role,freshness=None))
            except Exception as x: return q,role,time.monotonic()-t,[],f'{type(x).__name__} {x}'
            s=time.monotonic()-t; out=[]
            for y in r['results'][:3]:
                try:
                    o=(await e.inspect(InspectRequest(contract='agent-search/1',url=y['url'],query=q)))['outline'][0]; c=(await e.open(A.OpenRequest(contract='agent-search/1',url=y['url'],slice_id=o['slice_id'])))['content']
                except Exception as x: o,c={'tokens':0},f'{type(x).__name__} {x}'
                out.append((y['url'],o['tokens'],c))
            return q,role,s,out,''
    ok=0; res=await asyncio.gather(*(one(q,r) for q,r in F if re.search(pat,q,re.I)))
    for q,role,s,out,err in res:
        fs=F[(q,role)]; hit=[[bool(re.search(f,c,re.I)) for f in fs] for _,_,c in out]; good=bool(hit) and all(hit[0]); ok+=good
        print(f"\n{'OK  ' if good else 'MISS'} {s:4.1f}s {q} | {role} {err}")
        for (u,t,c),h in zip(out,hit): print('    ',''.join('Y' if x else '.' for x in h),f'{t:5}t',u[:112])
        if show and out: print('       ',' '.join(out[0][2].split())[:show])
    print(f'\n{ok}/{len(res)} first passages hold every fact'); w.shutdown()
if __name__=='__main__': asyncio.run(main(sys.argv[1] if len(sys.argv)>1 else '.',int(sys.argv[2]) if len(sys.argv)>2 else 5,int(sys.argv[3]) if len(sys.argv)>3 else 0))
