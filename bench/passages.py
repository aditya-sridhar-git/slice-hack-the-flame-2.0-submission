"""Print passages of one page as the engine sees it: python bench/passages.py URL 0,1,2"""
import asyncio,sys; sys.path.insert(0,'.')
import engine.api as A
async def main():
    e=A.build_engine(); d=await e.load(sys.argv[1],None,14)
    for i in map(int,sys.argv[2].split(',')): s=d.slices[i]; print(f'\n--- [{i}] {s.kind} {s.tokens}t {s.title}\n{s.content[:1500]}')
asyncio.run(main())
