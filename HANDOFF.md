# Handoff: where we are and how to continue

Written 26 December 2026, evening. Branch: `aaryan-40`.

## The short version

- We are building a search engine for AI agents for Hack the Flame 2.0. Theme: "Build a search engine for agents".
- The engine works end to end. It answers three calls: `find` (which pages), `inspect` (which parts of a page), `open` (the exact text).
- Best practice score so far: **25 of 40** (run 11), first on the practice board at that time.
- The code on this branch is newer than run 11: it builds on `aditya-40` with the changes listed under "What changed on `aaryan-40`". It has **not** had a practice run yet.
- The one-time **final run has not been used**. Only start it when the whole team agrees.

## Rules we agreed

- Practice mode only until we all agree to do the final. It can be done once.
- Practice runs used: **11** (39 left). The benchmark page now says 50 practice runs and one final, shared by "the same team name and IP address", with 10 submissions an hour and 3 a minute. There are now 40 practice tasks; earlier runs were scored on fewer.
- Only use a run after a real fix, with the tests and the local check passing.
- Never hard-code practice answers, URLs or roles. The final uses hidden tasks.
- We do not use the Produck plugin.
- Never commit `.env`, keys, or anything in `bench/logs` (it holds private run handles and result links).
- No AI co-author lines in commits.

Dates: finals open 26 Dec 18:00 IST, deadline 27 Dec 17:00 IST. Our own plan: features done by 11:00 and the final run by 14:00 on the 27th.

## Set up

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), Node, and Git Bash on Windows.

```sh
git switch aaryan-40
uv sync
cp .env.example .env      # then fill in the keys; get them privately, not through git
```

Run the tests (214, no network or keys needed):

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
| Blind questions for each kind of blocker | `.venv/Scripts/python bench/blind.py` |
| Unusual attack, login and outdated wording | `.venv/Scripts/python bench/wording.py` |
| Send a past run's searches all at once | `.venv/Scripts/python bench/rush.py bench/logs/TRACE.jsonl` |
| Replay a past run with its real timing | `.venv/Scripts/python bench/replay.py bench/logs/TRACE.jsonl 62` |
| **Practice run (uses one up)** | `NAME=... TEAM_NAME=opus-magnum EMAIL=... bash bench/practice.sh` |
| Read a run's score | `.venv/Scripts/python bench/result.py bench/logs/RUN.txt` |

- Ask Aditya for the exact `NAME` and `EMAIL`, so that runs stay under the same team.
- Traces are not in git. `rush.py` and `replay.py` need one, so ask for a file or make one with your own run.
- `replay.py` works, on Windows too. The benchmark's own test sites from run 8 still answered on 26 December.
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
| 9 (`aaryan-20`) | 16 of 20 | 4,695 |
| 10 | 22 of 40 | 2,567 |
| 11 | **25 of 40** | 2,508 |

## What failed in run 11

| Task | What we saw | Since then |
| --- | --- | --- |
| A1-07 Boeing | Right filing, but the restated 2017 table was opened | Fixed: the year asked for decides between tables |
| A7-13 Athens, A1-22 Croatia, A1-20 Barcelona, A1-21 Sydney | A page about one country came before the full table, or the page opened at the wrong part | Athens fixed locally; Barcelona and Sydney vary between tries; Croatia still wrong |
| A1-19 Michigan census | City rankings opened instead of state rankings | The choice between tables is fixed, but the right page often does not come first |
| A1-18 Saskatchewan | Right table first, but two extra pages made the reply too long | Not fixed |
| A5-07 ACL, A5-12 Go, A5-14 SQLite, B9-1, B9-2, H-MH-04, H-MH-07, H-MH-09 | Not traced fully | Open |

## What changed after run 8

- **Hidden text:** black text on a see-through background was taken for invisible, which threw away most of Microsoft's filing (8 passages instead of 448). Fixed in `clean.py`.
- **Tables:** `named_tables` in `rank.py` picks a table asked for by name without using Gemini. Long tables are cut into parts that keep their column names.
- **Pages:** the English edition of a translated page, the live article behind Wikipedia mirrors, and links named by the question's own words. Question-and-answer test sets are left out of the results.
- **Fewer Gemini requests:** ranking also chooses the passage in the first page, and the question and passages share one embedding request. In a side-by-side test of 10 searches, 41 requests instead of 55.
- **Slow models:** a backup request now goes to another model, never to the one that is already hanging.
- **From `aaryan-20`:** a second download when a page stalls, a time limit on `inspect`, shorter rests after 503, waiting for a key that is back soon, the best four passages together when Gemini gives no order, 40 pages judged on a site search, and clearer wording for "the edition before".

## What changed on `aaryan-40`

- **Gemini requests:** small questions of the same kind that arrive together share one request, identical questions are sent once, vectors are grouped, and all six keys take turns. Models that have actually answered go first; before, used-up and slow models took most requests. 11 version searches went from 62 text requests to 28. The full rehearsal went from 123 text and 27 vector requests to 101 and 7.
- **Finance tables:** the real statement now beats footnotes and tables of contents that mention it. Right on 19 of 19 checked filings (3 of the first 18 were wrong before), and on all 9 filings found for ten companies not looked at before.
- **Medal and standings tables:** a page whose table has a row for the subject comes before a page about the subject. Several addresses of one article count as one result.
- **Versions:** "as of" dates are read by code, and an answer from after that date is asked again. Pages that give the release day come first.
- **Pages that refuse us:** the text that comes with the Tavily search is used as a fallback, at no extra search cost.
- **Wikipedia refuses our direct visits** (403, robot policy) on Aaryan's machine. Its policy asks robots for a contact. Set `BOT_CONTACT` in `.env` to a public page to follow it; whether that lifts the block is not tested.

Checks on 26 December, on Aaryan's machine, with vectors mostly used up: `bench/blind.py` 17 of 18 first (`aditya-40` got 9 in the same conditions; the set was also used to find the finance bug, so it is no longer fully blind), `bench/regression.py` 11 of 12 first, `bench/wording.py` 30 of 30, official local check passed. A private rehearsal of the 40 practice tasks had the right page and passage first for 47 of 52 searches. That is not a benchmark score: it does not judge the final answer.

Still weak: A1-18 Saskatchewan and A1-23 Morocco are wrong; A5-07 ACL, A5-12 Go and one B9-1 role vary between tries.

## Do this next

1. Test the ACL question with and without the "count back only if" wording in `resolve` (`roles.py`): it got worse in one test after the merge, cause unknown.
2. Return fewer extra pages when the first one already answers the question.
3. Use run 12.
4. **Mind the reset time.** Daily Gemini limits come back at about 13:30 IST on the 27th. Do the final after that, with no heavy testing in between.

Known weak spots for the hidden tasks:

- `bench/blind.py`, 18 new questions over the blocker kinds: 17 right, all 17 first. The miss needed two unnamed steps (inventor, then college, then founding year).
- Unseen wording: on a fresh batch of 13 made-up attack, login and outdated pages, the engine got 9 right first time. All 30 cases pass now, but only because they were then fixed.
- Blind questions: the last run had a good answer in the top three for 11 of 12, and first for 10. The miss was the GitHub Team plan price for a finance role. Rerun on the 26th without embeddings: 11 of 12, all 11 first; the miss was GitHub Team plan for a security role. Neither has been rerun since the changes on this branch.
- The built-in role hints in `roles.py` (`COMMON`) cover finance, engineering and security, which are also practice roles. They are worded generally, but keep an eye on over-tuning.

## Not started

- The demo: the React app in `src/` still shows sample data. The plan is a side-by-side comparison page.
- `/verify` (checks a claim against a page) and an MCP server. Both are optional; drop MCP first.
- README for the engine, the write-up, and a demo video of 3 minutes or less.
- The hand-in needs a **public** GitHub repo; this one is private.

Questions for the organisers: is an entry without the Produck plugin eligible, where do we hand in, what is the exact deadline, and is the limit really 50 practice runs?
