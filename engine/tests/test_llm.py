import asyncio
import json
import logging
import time

import httpx
import pytest

from engine.llm import Gemini, LLMUnavailable

GOOD = {"candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]}


def gemini(handler, keys=("key-one", "key-two"), models=("m1", "m2"), **kw):
    calls = []

    async def h(request):
        key, model = request.headers["x-goog-api-key"], request.url.path.split("/")[-1].split(":")[0]
        calls.append((key, model))
        out = handler(key, model)
        if out == "hang":
            await asyncio.sleep(30)
        return httpx.Response(out, json=GOOD if out == 200 else {"error": "x"})
    g = Gemini(list(keys), list(models), httpx.AsyncClient(transport=httpx.MockTransport(h)), **kw)
    g.calls = calls
    return g


async def test_rate_limit_moves_to_the_next_key():
    g = gemini(lambda k, m: 429 if k == "key-two" else 200)
    assert await g.json("p", {}, 3) == {"a": 1}
    assert g.calls == [("key-two", "m1"), ("key-one", "m1")]


async def test_missing_model_moves_to_the_next_model_and_is_not_retried():
    g = gemini(lambda k, m: 404 if m == "m1" else 200)
    await g.json("p", {}, 3); await g.json("p", {}, 3)
    assert [m for _, m in g.calls] == ["m1", "m2", "m2"]


async def test_rejected_key_is_skipped_for_good():
    g = gemini(lambda k, m: 403 if k == "key-two" else 200)
    for _ in range(3):
        await g.json("p", {}, 3)
    assert [k for k, _ in g.calls].count("key-two") == 1


async def test_hanging_model_is_left_behind():
    g = gemini(lambda k, m: "hang" if m == "m1" else 200, attempt_seconds=0.4)
    assert await g.json("p", {}, 3) == {"a": 1}


async def test_everything_failing_stays_inside_the_time_limit():
    g = gemini(lambda k, m: "hang")
    started = time.monotonic()
    with pytest.raises(LLMUnavailable):
        await g.json("p", {}, 0.6)
    assert time.monotonic() - started < 1.2


async def test_keys_never_reach_logs_or_errors(caplog):
    caplog.set_level(logging.DEBUG)
    g = gemini(lambda k, m: 500)
    with pytest.raises(LLMUnavailable) as e:
        await g.json("p", {}, 1)
    assert "key-one" not in caplog.text + str(e.value) and "key-two" not in caplog.text + str(e.value)


async def test_slow_answer_is_overtaken_by_another_model():
    g = gemini(lambda k, m: "hang" if m == "m1" else 200, keys=("one",), hedge_seconds=0.1)
    started = time.monotonic()
    assert await g.json("p", {}, 5) == {"a": 1} and time.monotonic() - started < 1


async def test_a_refused_key_rests_for_as_long_as_google_says():
    daily = '{"quotaId": "EmbedContentRequestsPerDayPerProjectPerModel-FreeTier", "retryDelay": "83198s"}'
    g = gemini(lambda k, m: 200)
    g._bench(0, "m1", 429, daily); g._bench(1, "m1", 429, '{"quotaId": "RequestsPerMinute", "retryDelay": "12s"}')
    assert g.rest[(0, "m1")] - time.monotonic() > 83000 and 10 < g.rest[(1, "m1")] - time.monotonic() <= 13
    g._bench(1, "m2", 429, "no details")
    assert 40 < g.rest[(1, "m2")] - time.monotonic() <= 45


async def test_waits_for_a_key_that_is_back_in_time_and_gives_up_on_one_that_is_not():
    g = gemini(lambda k, m: 200, keys=("one",), models=("m1",))
    g.rest[(0, "m1")] = time.monotonic() + 0.3
    assert await g.json("p", {}, 3) == {"a": 1}
    g.rest[(0, "m1")] = time.monotonic() + 60
    started = time.monotonic()
    with pytest.raises(LLMUnavailable):
        await g.json("p", {}, 3)
    assert time.monotonic() - started < 0.5
