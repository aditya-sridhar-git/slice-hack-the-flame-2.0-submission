# Handoff: where we are and how to continue

Written 26 December 2026, about 14:30 IST. Branch: `search-engine`.

## The short version

- We are building a search engine for AI agents for Hack the Flame 2.0. Theme: "Build a search engine for agents".
- The engine works end to end. It answers three calls: `find` (which pages), `inspect` (which parts of a page), `open` (the exact text).
- Best practice score so far: **11 of 14** (run 7). The latest, run 8, scored **10 of 14**.
- The code on this branch is the run 8 version. It fixed one task and broke two others, very likely because of how page reading is queued (see "Do this next").
- The one-time **final run has not been used**. Only start it when the whole team agrees.

## Rules we agreed

- Practice mode only until we all agree to do the final. It can be done once.
- Practice runs used: **8**. The benchmark site listed 20 per team, 10 an hour and 3 a minute. We have since heard the limit is 50, but have not confirmed it. Treat runs as scarce.
- Only use a run after a real fix, with the tests and the local check passing.
- Never hard-code practice answers, URLs or roles. The final uses hidden tasks.
- We do not use the Produck plugin.
- Never commit `.env`, keys, or anything in `bench/logs` (it holds private run handles and result links).
- No AI co-author lines in commits.

Dates: finals open 26 Dec 18:00 IST, deadline 27 Dec 17:00 IST. Our own plan: features done by 11:00 and the final run by 14:00 on the 27th.

## Set up

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), Node, and Git Bash on Windows.

```sh
git switch search-engine
uv sync
cp .env.example .env      # then fill in the keys; get them privately, not through git
```

Run the tests (149, no network or keys needed):

```sh
.venv/Scripts/python -m pytest -q engine/tests
```

Commands below use the Windows path `.venv/Scripts/python`. On Mac or Linux it is `.venv/bin/python`, and `bench/practice.sh` needs the same change.

## Everyday commands

| What | Command |
| --- | --- |
| Start the engine | `.venv/Scripts/python -m engine.api --port 8787` |
| Try one question | `.venv/Scripts/python bench/dev.py "your question" --role finance` |
| Official local check (free, unlimited) | `MODE=check PORT=8787 ENGINE_NAME=Slice ENGINE_CMD=".venv/Scripts/python -m engine.api --port 8787" bash bench/run-benchmark.sh` |
| Blind questions that are not benchmark tasks | `.venv/Scripts/python bench/regression.py` |
| Unusual attack, login and outdated wording | `.venv/Scripts/python bench/wording.py` |
| Send a past run's searches all at once | `.venv/Scripts/python bench/rush.py bench/logs/TRACE.jsonl` |
| Replay a past run with its real timing | `.venv/Scripts/python bench/replay.py bench/logs/TRACE.jsonl 62` |
| **Practice run (uses one up)** | `NAME=... TEAM_NAME=opus-magnum EMAIL=... bash bench/practice.sh` |
| Read a run's score | `.venv/Scripts/python bench/result.py bench/logs/RUN.txt` |

- Ask Aditya for the exact `NAME` and `EMAIL`, so that runs stay under the same team.
- Traces are not in git. `rush.py` and `replay.py` need one, so ask for a file or make one with your own run.
- `replay.py` is new and **has never finished a run yet**: it was stopped partway.
- Do not put a time limit on a practice run. One was killed partway that way and had to be resumed.
- The local tools use the same Gemini quota as real runs. Wait a few minutes between a heavy local test and a practice run.

## How it works

```
find    -> work out what is meant -> search -> load pages -> clean -> slice -> rank -> Gemini orders the top pages
inspect -> load page -> rank its slices -> best passages first, plus warnings
open    -> the exact slice, by ID
```

| File | Job |
| --- | --- |
| `engine/api.py` | The three endpoints, worker processes, trace file |
| `engine/service.py` | The main flow and its time limits (`find` aims to finish in 16.5 s; the benchmark allows 20) |
| `engine/fetch.py` | Safe page loading, sign-in with a supplied account, PDFs |
| `engine/clean.py` | Removes hidden text and orders aimed at AI agents |
| `engine/slice.py` | Cuts pages into passages of about 300 tokens and keeps tables whole |
| `engine/rank.py` | Keyword search (SQLite FTS5) plus vector search (`sqlite-vec`) |
| `engine/roles.py` | Role needs, indirect questions ("the most recent edition"), Gemini ordering |
| `engine/trust.py` | Dates, official sources, copied or outdated pages |
| `engine/filings.py`, `caselaw.py`, `court.py` | Direct lookups for SEC filings and US court opinions |
| `engine/llm.py` | Gemini, rotating keys and models when one fails |

Pages and vectors are kept in memory only. Nothing is indexed ahead of time. The original plan is in `docs/superpowers/specs/`; where it differs, the code is right.

## Scores

| Run | Solved | Median tokens |
| --- | --- | --- |
| 1 to 5 | 2, 4, 6, 5, 6 of 8 | |
| 6 | 6 of 14 (interrupted and resumed) | 1,535 |
| 7 | **11 of 14** | 3,245 |
| 8 | 10 of 14 | 3,870 |

After run 7 we were first on the practice board.

## What failed in run 8

| Task | What we saw | Confidence |
| --- | --- | --- |
| A1-07 Boeing | The right filing came first, but `inspect` on it timed out after 13 s | Seen in the trace |
| B9-1 mobile kitchen roles | Searches took 16 to 19 s and Gemini had no time to order the results by role | Seen in the trace |
| A5-07 ACL papers | The 2026 file came first. The 2025 one did not: that search also ran out of time. It works locally in a small group of four questions | Seen in the trace |
| B9-2 Cloudflare | Finance gave the $5 minimum but not the $0.30 per extra million: the passage took a section's introduction and left out its price table. Engineering and security had their facts | Seen in the trace |

## Do this next

1. **Find out why Boeing timed out, using the run 8 trace.** The shared pool is now an unlikely cause:
   - The real Boeing 10-K (3.3 MB) takes 0.9 s to read. An ACL paper takes about 0.15 s.
   - A live burst of 12 searches did not reproduce the slowdown: searches took 5 to 11 s, the Boeing `inspect` 0.8 s, and the median wait for a worker was 0.0 s.
   - In a simulated burst of 12 searches, small pages did wait up to 3.4 s. An even split into three pools fixed that but slowed big filings from 4.3 s to 7.3 s.
   - `inspect` allows 11 s to download plus 2 to 3 s for a rescue, which matches the 13 s timeout. So a slow **download** is the better guess, still not proven. In the trace, "The page took too long to load." means the download; "This took too long." means something later.
2. **Done: a section's table comes with its introduction** (`_bundle` in `service.py`). The live Cloudflare page now gives finance both the $5 and the $0.30.
3. **Done: fewer wasted Gemini requests.** Many of the 429 errors are a **daily** limit, not a short one. Each key gets 1,000 embedded texts a day (every text in a batch counts), and most larger models allow 20 requests a day. A used-up key now rests until Google says it is back, and pages of 18 passages or fewer no longer use embeddings unless Gemini fails to order them.
4. **Mind the reset time.** On 26 December at 14:23 IST all three keys were out of embeddings until about 13:30 IST on the 27th. Do the final run after that reset, and do no heavy local testing between the reset and the run.
5. Replay the run 8 trace, then use run 9.

Known weak spots for the hidden tasks:

- Unseen wording: on a fresh batch of 13 made-up attack, login and outdated pages, the engine got 9 right first time. All 30 cases pass now, but only because they were then fixed.
- Blind questions: the last run had a good answer in the top three for 11 of 12, and first for 10. The miss was the GitHub Team plan price for a finance role. Rerun on the 26th without embeddings: 11 of 12, all 11 first; the miss was GitHub Team plan for a security role.
- The built-in role hints in `roles.py` (`COMMON`) cover finance, engineering and security, which are also practice roles. They are worded generally, but keep an eye on over-tuning.

## Not started

- The demo: the React app in `src/` still shows sample data. The plan is a side-by-side comparison page.
- `/verify` (checks a claim against a page) and an MCP server. Both are optional; drop MCP first.
- README for the engine, the write-up, and a demo video of 3 minutes or less.
- The hand-in needs a **public** GitHub repo; this one is private.

Questions for the organisers: is an entry without the Produck plugin eligible, where do we hand in, what is the exact deadline, and is the limit really 50 practice runs?
