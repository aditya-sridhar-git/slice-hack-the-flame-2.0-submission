import json

from engine.caselaw import CaseLaw
from engine.fetch import Fetched
from .helpers import FakeLLM, engine, page

CASE = {"name_abbreviation": "Doe v. Roe", "decision_date": "2005-07-12", "court": {"name_abbreviation": "Fed. Cir."}}


class Fake:
    def __init__(self): self.asked = []
    async def get(self, url, seconds=8, account=None, is_wall=None):
        self.asked.append(url)
        return Fetched(url, 200, "application/json", json.dumps(CASE))


async def test_a_citation_finds_the_published_opinion():
    f = Fake()
    hit = (await CaseLaw(f).find("Doe v. Roe, 415 F.3d 13 (Fed. Cir. 2005) claim terms", 5))[0]
    assert f.asked == ["https://static.case.law/f3d/415/cases/0013-01.json"]
    assert hit.url == "https://static.case.law/f3d/415/html/0013-01.html" and hit.title == "Doe v. Roe, 415 F.3d 13 (Fed. Cir. 2005)" and hit.date == "2005-07-12"


async def test_no_citation_no_lookup():
    f = Fake()
    assert await CaseLaw(f).find("tenant rights in 2005", 5) == [] and f.asked == []


async def test_indirect_questions_are_resolved_and_direct_ones_are_not():
    asked = []
    def reply(p):
        asked.append(p)
        return {"needs": "ExampleConf 2025", "searches": ["ExampleConf 2025 proceedings"]}
    e = engine({}, {}, FakeLLM(reply))
    assert await e.roles.resolve("papers accepted at the edition before the most recent ExampleConf") == ("ExampleConf 2025", ["ExampleConf 2025 proceedings"])
    assert await e.roles.resolve("Acme widget price") == ("", []) and len(asked) == 1


async def test_what_is_meant_is_worked_out_from_the_search_results():
    asked = []
    def reply(p):
        asked.append(p)
        return {"needs": "Ann Lee, born 1801", "searches": ["Ann Lee born"]}
    e = engine({}, {}, FakeLLM(reply))
    await e.roles.resolve("birth year of the person the longest canal is named after", ["- Lee Canal: named for Ann Lee"])
    assert "named for Ann Lee" in asked[0] and "not from memory" in asked[0]
