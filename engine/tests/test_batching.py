import asyncio
import json
import re

import httpx
import pytest

from engine.llm import Gemini, LLMUnavailable

ONE = {"type": "OBJECT", "properties": {"x": {"type": "STRING"}}}


def gemini(reply=None, keys=("a", "b", "c"), **kw):
    """Answers each task with the word after "say", like a model that reads carefully."""
    sent = []

    async def h(request):
        body = json.loads(request.content)
        sent.append((request.headers["x-goog-api-key"], body))
        if "requests" in body:
            return httpx.Response(200, json={"embeddings": [{"values": [float(len(r["content"]["parts"][0]["text"]))]} for r in body["requests"]]})
        text = body["contents"][0]["parts"][0]["text"]
        await asyncio.sleep(0.02)
        tasks = re.findall(r"=== TASK (\d+) ===\nsay (\w+)", text)
        out = {"answers": [{"task": int(n), "answer": {"x": w}} for n, w in tasks]} if tasks else {"x": re.search(r"say (\w+)", text)[1]}
        out = reply(out) if reply else out
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(out)}]}}]})
    g = Gemini(list(keys), ["m"], httpx.AsyncClient(transport=httpx.MockTransport(h)), **kw)
    g.log = sent
    return g


async def test_small_questions_travel_together_and_each_gets_its_own_answer():
    g = gemini()
    got = await asyncio.gather(*(g.json(f"say {w}", ONE, 3, together=True) for w in ("red", "green", "blue")))
    assert [r["x"] for r in got] == ["red", "green", "blue"] and len(g.log) == g.sent == 1


async def test_a_question_left_out_of_a_shared_answer_is_asked_alone():
    g = gemini(lambda o: {"answers": o["answers"][:1]} if "answers" in o else o)
    got = await asyncio.gather(*(g.json(f"say {w}", ONE, 5, together=True) for w in ("red", "green")))
    assert [r["x"] for r in got] == ["red", "green"] and len(g.log) == 2


async def test_a_single_question_and_big_questions_are_sent_as_they_are():
    g = gemini()
    assert (await g.json("say red", ONE, 3, together=True))["x"] == "red" and "TASK" not in str(g.log[0])
    await asyncio.gather(g.json("say one", ONE, 3), g.json("say two", ONE, 3))
    assert len(g.log) == 3


async def test_more_questions_than_fit_are_split():
    g = gemini()
    words = [f"w{i}" for i in range(14)]
    got = await asyncio.gather(*(g.json(f"say {w}", ONE, 5, together=True) for w in words))
    assert [r["x"] for r in got] == words and len(g.log) == 3


async def test_the_same_question_is_sent_once():
    g = gemini()
    a, b = await asyncio.gather(g.json("say red", ONE, 3), g.json("say red", ONE, 3))
    a["x"] = "changed"
    assert b["x"] == "red" and (await g.json("say red", ONE, 3))["x"] == "red" and len(g.log) == 1


async def test_a_failed_question_can_be_asked_again():
    g = gemini(lambda o: "nonsense" if g.sent == 1 else o)
    g.keys = []
    with pytest.raises(LLMUnavailable):
        await g.json("say red", ONE, 1)
    g.keys = ["a"]; g.sent = 5
    assert (await g.json("say red", ONE, 3))["x"] == "red"


async def test_vectors_travel_together_in_the_right_order_even_if_the_first_caller_leaves():
    g = gemini()
    first = asyncio.create_task(g.embed(["x"], ["K"], 3)); await asyncio.sleep(0.02)
    rest = [asyncio.create_task(g.embed(t, ["K"] * len(t), 3)) for t in (["ab", "abc"], ["abcd"])]
    await asyncio.sleep(0.02); first.cancel()
    assert await rest[0] == [[2.0], [3.0]] and await rest[1] == [[4.0]] and len(g.log) == 1


async def test_vectors_stay_under_the_size_of_one_request():
    g = gemini()
    out = await asyncio.gather(*(g.embed(["x" * (i + 1)] * 60, ["K"] * 60, 3) for i in range(2)))
    assert [o[0] for o in out] == [[1.0], [2.0]] and sorted(len(b["requests"]) for _, b in g.log) == [60, 60]


async def test_keys_take_turns():
    g = gemini(keys=("a", "b", "c", "d", "e", "f"))
    for i in range(12):
        await g.json(f"say w{i}", ONE, 3)
    used = [k for k, _ in g.log]
    assert sorted(used[:6]) == sorted(used[6:]) == list("abcdef")


async def test_a_model_that_never_answered_is_not_tried_while_another_works():
    asked = []

    async def handler(request):
        model = str(request.url).split("/models/")[1].split(":")[0]
        asked.append(model)
        if model == "works" and asked.count("works") == 2:
            await asyncio.sleep(3)  # One slow answer: the backup goes to the same model on another key.
        return httpx.Response(200 if model == "works" else 429, json={"candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]})
    g = Gemini(["k1", "k2", "k3"], ["used-up", "works"], httpx.AsyncClient(transport=httpx.MockTransport(handler)), hedge_seconds=0.05)
    await g.warm_up()
    g.speed = {"works": 9.0, "used-up": 0.1}
    for i in range(3):
        assert await g.json(f"q{i}", {}, 2) == {"a": 1}
    assert "used-up" not in asked[4:] and asked.count("works") == 5
