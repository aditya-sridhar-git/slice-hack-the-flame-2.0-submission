# Handoff: where we are and how to continue

Written 26 December 2026, just before midnight IST. Branch: **`aditya-55`**.

## The short version

- We are building a search engine for AI agents for Hack the Flame 2.0. It answers three calls: `find` (which pages), `inspect` (which parts of a page) and `open` (the exact text).
- Best practice score: **50 of 55** (run 22). **The engine on this branch is the code that scored it** (commit `f0560e0`; later commits only add this note and test tools). Continue from here, not from `main` or the older branches.
- The leaders had 54 when we last looked. Seven tasks changed between pass and fail from run 21 to run 22, so the same kind of question must give the same answer every time. That is where most of the last points came from.
- The **one final run has not been used**. Only start it when the whole team has said yes.

## Rules we agreed

- Practice mode only until we all agree on the final. It can be done once.
- **22 of 50 practice runs used, 28 left.** The benchmark counts them by team name and IP address, with at most 10 submissions an hour and 3 a minute.
- Use a run only after a real fix, with the tests and the local check passing.
- Never hard-code practice answers, URLs or roles. The final uses hidden tasks, so every fix has to be a general rule.
- We do not use the Produck plugin.
- Never commit `.env`, keys or anything in `bench/logs`. The `.txt` logs hold private run handles: do not share them at all. Share `.jsonl` traces only privately.
- No AI co-author lines in commits.

## Set up

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), and Git Bash on Windows (Node only for the frontend).

```sh
git fetch && git switch aditya-55
uv sync
cp .env.example .env      # then fill it in; get the values from Aditya privately, not through git
.venv/Scripts/python -m pytest -q engine/tests      # 283 passed; needs no network or keys
```

In `.env`:

- `TAVILY_API_KEY`: one run uses roughly 350 to 400 credits (our estimate).
- `GEMINI_API_KEY_1`, `_2`, `_3` and so on: every name that starts this way is used. The daily limit belongs to a Google **project**, so extra keys from a used-up project do not help.
- `GEMINI_MODELS=gemini-3.8-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.6-flash,gemini-3-flash-preview,gemini-4-hydrogen,gemini-flash-lite-latest,gemini-3.1-flash-lite-preview,gemini-4-helium`
- `BOT_CONTACT` is optional and goes to Wikipedia only.

On Mac or Linux the path is `.venv/bin/python`.

## Everyday commands

| What | Command |
| --- | --- |
| Which Gemini keys still work | `.venv/Scripts/python bench/keys.py` |
| Try one question | `.venv/Scripts/python bench/dev.py "your question" --role finance` |
| **Is my change steadier than an earlier commit?** | `.venv/Scripts/python bench/compare.py "Go first\|Ruby" --against f0560e0 --passes 3` |
| Role questions, with a check for the facts | `.venv/Scripts/python bench/roles_live.py "Lambda\|Cloud Run\|Cloudflare"` (`.` for all) |
| Passages of one page as the engine sees it | `.venv/Scripts/python bench/passages.py URL 0,1,2` |
| Official local check (free, unlimited) | `MODE=check PORT=8787 ENGINE_NAME=Slice QUERY="2012 Summer Olympics medal table Hungary total medals" ENGINE_CMD=".venv/Scripts/python -m engine.api --port 8787" bash bench/run-benchmark.sh` |
| **Practice run (uses one up, about 6 minutes)** | `NAME=... TEAM_NAME=opus-magnum EMAIL=... bash bench/practice.sh` |
| Read a run's score | `.venv/Scripts/python bench/result.py bench/logs/RUN.txt` |

- In the table `\|` stands for a plain `|`.
- Ask Aditya for the exact `NAME` and `EMAIL`, so that runs stay under the same team.
- Do not put a time limit on a practice run and keep the laptop plugged in and awake. Close other programs: with under 2 GB of memory free, pages arrived late and results got worse.
- Live tools use the same Gemini and Tavily allowance as real runs. Do not test while somebody else is doing a run with the same keys.
- `bench/questions.json` holds the runner's own searches, for testing only. The engine never reads it.
- `bench/blind.py`, `regression.py`, `wording.py`, `rush.py` and `replay.py` are older tools and were not rerun on this code.

## Do this next

1. **"The one before the newest"** (A5-07, A5-12, A5-13). In run 22 all three failed on that half of the question. The first page was the list of all releases (Go, Ruby) or this year's volume (ACL) instead of the earlier version's own page. In the runs that passed, that own page came first.
   - Likely cause, **not confirmed**: Gemini did not work out which version was meant (`Roles.resolve` in `engine/roles.py`, limit 4 s), and the fallback without Gemini (`series_asked` and `same_page_of` in `engine/facts.py`) did not put the right page first either.
   - Idea: when `series_asked` can read the right version from a release list, put that version's own page first even when Gemini gave nothing.
2. **Two tasks that have never passed**, cause unknown:
   - **A7-14**, PostgreSQL 18 numeric types: `missing_fact`, although we return the table with the right rows. Other teams pass all the table tasks, so it can be won.
   - **B9-5**, AWS Lambda for three roles: `missing_fact`, although the three first pages contain the free million requests, 10,240 MB and the customer managed key. The replies are also long (about 11,000 tokens).
3. **Amazon SQS for finance** missed in almost every live test and for engineering once. It is not a practice task, but the final may have something like it.
4. **Shorter replies.** Our median is 2,256 tokens; most teams near the top had 334 to 1,271.

## What we learned

- **The first result decides.** The runner inspects the top three results and opens the first passage of each. In every solved task we checked, the first result's passage held the fact.
- The benchmark page prints the wording of every practice task, so read it there instead of guessing what is wanted: https://hack.produck.dev/flame/benchmark/
- Grades: `missing_fact` (not in what was opened), `wrong_source`, `wrong_order` (the right page was not first), `same_results` (two questions got the same first page).
- **Tried and taken out:** loading the first search's pages early for every question. Gemini's deciding step then failed about three times as often. It is kept only for a role's usual searches and for the one article on the thing itself.
- The step that works out who or what is meant asks two models at once, because one often hangs.
- `engine/__init__.py` marks the missing module `sniffio` as missing. Without that, every page request searches the disk for it several times and holds up all other requests.
- A maker's manual can be at `docs.`, `developers.` or `learn.`; the engine takes the address the results show.

## Scores

| Run | Solved | Median tokens |
| --- | --- | --- |
| 11 | 25 of 40 | 2,508 |
| 14 to 18 | 36, 40, 42, 41, 41 of 55 | 1,273 to 1,937 |
| 19 | 48 of 55 | 2,248 |
| 20 | 49 of 55 | 2,247 |
| 21 | 47 of 55 | 1,948 |
| **22** | **50 of 55** | 2,256 |

Every task that failed at least once in runs 19 to 22 (oldest of runs 14 to 22 on the left, `.` passed, `x` failed). The other 40 passed all four times.

| Task | Runs 14 to 22 | About |
| --- | --- | --- |
| A5-07 | `xxx.x..xx` | ACL accepted papers, newest and previous |
| A5-09 | `.x...x.x.` | Two newest Django LTS series |
| A5-12 | `x.xxx...x` | Two newest Go series |
| A5-13 | `........x` | Two newest Ruby 3.x series |
| A7-14 | `xxxxxxxxx` | PostgreSQL 18 numeric types |
| A7-16 | `......x..` | IANA character sets |
| B9-1 | `...x..x..` | Mobile kitchen, three people |
| B9-2 | `xxxxxx...` | Cloudflare Workers, three roles |
| B9-5 | `xxxxxxxxx` | AWS Lambda, three roles |
| B9-6 | `xxxxxxx..` | Google Cloud Run, three roles |
| H-MH-02 | `..x....x.` | Harvard and BC's longest river |
| H-MH-04 | `xxxxxxxx.` | Eiffel Tower and Statue of Liberty |
| H-MH-09 | `xxxxx..x.` | Brooklyn Bridge designer |
| H-MH-10 | `xxxxxx...` | Mother, daughter and son-in-law, chemistry prizes |
| H-MH-13 | `xxxxx..x.` | Transistor laureates |

## How it works

```
find    -> work out what is meant -> search -> load pages -> clean -> slice -> rank -> Gemini orders the top pages -> rules decide the first page
inspect -> load page -> rank its slices -> best passages first, plus warnings
open    -> the exact slice, by ID
```

| File | Job |
| --- | --- |
| `engine/api.py` | The three endpoints, worker processes, trace file |
| `engine/service.py` | The main flow and its time limits (`find` aims to finish in 16.5 s; the benchmark allows 20). The rules for the first page are near the end of `find` |
| `engine/roles.py` | What each role needs, questions that name something indirectly, Gemini ordering |
| `engine/facts.py` | Which fact a question wants, whether a passage states it, versions and release lists |
| `engine/search.py` | Tavily, the real address behind copies and mirrors |
| `engine/rank.py` | Keyword search (SQLite FTS5), vector search (`sqlite-vec`), picking table rows |
| `engine/fetch.py` | Safe page loading, sign-in with a supplied account, PDFs |
| `engine/clean.py` | Removes hidden text and orders aimed at AI agents |
| `engine/slice.py` | Cuts pages into passages and keeps tables whole |
| `engine/trust.py` | Dates, official sources, copied or outdated pages |
| `engine/encyclopedia.py`, `standards.py`, `filings.py`, `caselaw.py`, `court.py` | Direct lookups: Wikipedia, numbered standards, SEC filings, US court opinions |
| `engine/llm.py` | Gemini, moving to another key or model when one fails |

Tests for the newest rules: `engine/tests/test_steady.py` (same first page every time) and `test_roles_first.py` (roles). Write a failing test with a made-up site first, then the rule.

## The final, 27 December (IST)

1. 13:30: Gemini's daily limits reset. No heavy testing with the shared keys after that.
2. About 13:45: check the keys, run the tests and the local check, then one practice run.
3. By 14:30: the team picks the version.
4. By 15:00: the final. The deadline is 17:00.

`bench/practice.sh` always starts a practice run, so the final needs its own command with `MODE=final`. Use the same name, team name and email, and keep both log files.

## Not started

- The demo: the React app in `src/` still shows sample data.
- README for the engine, the write-up, and a demo video of 3 minutes or less.
- The hand-in needs a **public** GitHub repo; this one is private. Check the whole history for secrets first.
- Questions for the organisers: is an entry without the Produck plugin eligible, and where do we hand in?
