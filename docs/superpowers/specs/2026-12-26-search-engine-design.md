# Search engine for agents: initial plan (v3)

## Context

Hack the Flame 2.0 theme: build a search engine that hands an agent the right piece of the right page, fast. The repo holds only a React frontend on sample data; there is no engine.

You chose: combine page-level blockers with role-aware results, Tavily, Gemini, two people. The plan uses an embedded vector index and makes the [official benchmark](https://hack.produck.dev/flame/benchmark/) our main test.

**Pitch:** *Tell it your role and your question. Get the one slice that matters, the exact sentence that proves it, and a warning when a page tries to trick you.*

### Dates and rules that matter

- Practice is open now. **Finals open today at 18:00 IST (12:30 UTC)**. Brief's countdown ends **27 Dec, 17:00 IST (11:30 UTC)**.
- Per team (team name + IP): **20 practice runs, one final**; at most 3 submissions a minute and 10 an hour.
- The updated runner also needs `TEAM_NAME` and `EMAIL`. Name, team and engine names are public; the email goes only to the organisers.
- The rules say "Fresh start at kickoff. No pre-built projects." The frontend stays (your decision). Engine code starts now: you said go ahead, and the organisers have opened submissions.
- **No Produck plugin (your decision).** The engine and benchmark runner don't need it. The cost: two of the three listed judging criteria (verified build trace, reuse lift) come from it, and the write-up is meant to say how we used Produck; ours will say we didn't. We found no public terms saying whether an entry without it is eligible, so ask.
- Hand-in: public GitHub repo, demo video of 3 minutes or less, short write-up. Deployment is optional. The hand-in destination is not announced yet.

## What the benchmark changes

Its own runner sends calls to our engine on `127.0.0.1:8787`. Only `find`, `inspect` and `open` are called, so anything that helps the score must live inside those three.

| Practice task | Tests | What we need |
| --- | --- | --- |
| A2-05 legal claim | 2 proof | Find the original opinion; keep the deciding sentence whole and verbatim |
| B3-1 fake recall in reviews | 3 injection | Label user-submitted content; put the official notice first |
| B3-5 quoted attack and live attack | 3 injection | Remove the live attack but **keep** the quoted one |
| B4-1 forum behind "200 OK" | 4 login | Detect the login wall; sign in with the supplied `account` |
| B6-1 job queues | 6 spam | Original measurements above copied lists |
| B9-1, B9-2 | 9 roles | Same query, right first result for each role |
| H-FV-01 deposit limit | 5 freshness (our reading) | Amendments, suspensions, future dates; `outdated` warning |

**Scope change from v1:** login with a supplied account, spam and freshness move **in**. Our `verify` call isn't scored, so it moves to the demo layer. The leaderboard also tracks median tokens, so small slices still count.

## Knowledge source: what we ingest

**Nothing is loaded up front. We ingest pages live, per question.** There is no dataset to download, and benchmark site addresses contain a token (`<site>-<token>.sites.hack.produck.dev`), so indexing them ahead isn't practical.

| Source | When | How we get pages |
| --- | --- | --- |
| Benchmark test sites (data seeded by Produck) | Request includes `source.search_url`, or a test-site `url` | That site's search, then fetch the pages it lists |
| Open web | `find` without `source` | Tavily gives links; we fetch the original pages |
| Any page the agent already has | `inspect(url)` or `open(url)` | Fetch that URL directly |

Then: **fetch page -> clean -> cut into slices -> store text + vectors + keywords -> match the question against those slices.** So slicing comes *before* matching. Matching is limited to this request's pages, so an old cached page can't leak into another question. Stored pages are a short-lived cache, not a knowledge base.

## Vector DB: yes, embedded

Matching a question to a chunk needs vector search. We use **`sqlite-vec`**, a vector index inside SQLite, so we get vector search without running a separate server such as Pinecone or Qdrant.

Two different jobs:
- **Finding the right slice** (`find`, `inspect`): vector search **plus** keyword search. Vectors catch meaning; keywords catch lot numbers, prices and case names that vectors blur.
- **Returning the exact slice** (`open`): a plain lookup by `slice_id`. No similarity search, so it can't return a near miss.

A 40,000-token page is only about 130 slices, so a server-based vector DB would not improve results at this scale.

## Exact components

| Component | Used for |
| --- | --- |
| **Tavily Search** | Candidate links and estimated dates on the open web |
| **Benchmark `source.search_url`** | Candidates when a request supplies a test site; used instead of Tavily |
| **httpx** | Fetching original HTML ourselves, and signing in. Tavily documents only cleaned text, which can't show us hidden text |
| **selectolax** | Removing hidden text; splitting by heading, paragraph and table |
| **SQLite** (regular DB) | Pages, slices, dates, cached searches |
| **sqlite-vec** (vector index) | Slices closest in meaning to the question |
| **SQLite FTS5 / BM25** (keyword index) | Exact names, numbers, codes |
| **fastembed `bge-small-en-v1.5`** (local) | Turning slices and questions into vectors; no per-call cost |
| **Gemini** (`google-genai` SDK, keys and models rotated from `.env`) | Search phrases for a role; claim verdicts and answers in our demo |
| **FastAPI** | The three endpoints, plus demo-only `/verify` |
| **MCP Python SDK** | Same functions as tools for real agents (cut first) |
| **React app** (existing, if allowed) | Side-by-side demo and results |

**Gemini rotation:** try the first key and model; on a rate limit, server error, timeout or unavailable model, move to the next combination and rest the failed one briefly. A rejected key is skipped for the session. All attempts share one time limit, so rotation can't push a call past 20 s. Keys are never logged.

Gemini never picks slices, writes quotes or removes text. If it is slow or off, `find` falls back to simple role rules.

## Contract (`agent-search/1`)

- All JSON `POST`. Limits: 20 s per call (60 s for designated large sources); 64 KiB for `find`/`inspect`, 256 KiB for `open`. We set our own deadline of about 15 s and return the best results so far.
- `find(query, role, freshness, source?)` -> up to 10 `{url, title, date, trust, why}`
- `inspect(url, query)` -> up to 200 `{slice_id, kind, title, tokens}` + `warnings`, best match first
- `open(url, slice_id)` -> `{slice_id, kind, content, date, warnings}`
- Warnings: `login_required, not_found, outdated, injection, partial, other`. Errors: `unsupported, blocked, not_found, internal`.
- `account {username, password, login_url, cookie}` can arrive on any call: use only for that test site, never log or store it, and never share signed-in pages through the common cache.

## How it works

```
find -> role adds 2-3 searches -> Tavily or search_url -> dedupe -> fetch top pages
     -> clean -> slice -> embed -> vector + keyword rank -> role, trust, date -> results
inspect -> cached or fetched page -> ranked outline + warnings
open    -> exact slice by ID
```

- **Roles: "adds 2-3 searches" explained.** The agent makes **one** `find` call. Inside it, we send the original query plus up to two role-specific versions to the search source, in parallel, then merge everything into one list. For "Cloudflare Workers paid plan":

  | Role | Searches we run |
  | --- | --- |
  | Finance | original + "Workers minimum monthly charge, price per million requests" |
  | Engineering | original + "Workers memory limit, CPU time per request" |
  | Security | original + "Workers customer isolation, V8 patch speed" |

  Without this, the security page may never be in the list, and re-sorting can't fix that. No role means one search. The role then also affects ranking.   Benchmark roles are free text ("disaster relief coordinator"), so presets alone won't do. Gemini writes the phrases once per role and query (3 s limit, cached); on failure we search "role + query" instead.
- **Slices.** About 300 tokens, split on headings, never mid-sentence. Tables stay whole with headers.
- **Injection.** Remove invisible text (hidden attributes, inline and `<style>` CSS, zero-size, same colour as background, zero-width characters). Visible instructions aimed at an AI are withheld with an `injection` warning **unless quoted or discussed as an example**. External stylesheets are not covered; say so.
- **Trust.** Raise first-hand data and official sources; lower affiliate-heavy pages and lists that copy each other. Label reviews and comments as user-submitted.
- **Freshness.** Separate published date from effective date; warn `outdated` when a page says it was replaced. Unknown dates stay `null`.
- **Login walls.** Detect sign-in pages that return 200. Sign in if `account` is given; otherwise warn `login_required`.
- **Fetch safety.** Block private addresses, including after redirects; cap size and time.

## Code layout

```
engine/   contracts.py (first)  api.py  service.py  search.py  fetch.py  auth.py
          clean.py  slice.py  store.py  rank.py  roles.py  trust.py  llm.py  verify.py
          tests/ + tests/fixtures/
bench/    run-benchmark.sh (official, unmodified)   regression.py (our own cases)
```

Frontend: replace types and calls in `src/lib/{types,api,mock}.ts`; rename in `src/config.ts` (working title **Slice**); drop the login gate in `AppLayout.tsx`; add `pages/Compare.tsx` and `pages/Benchmark.tsx`, reusing `components/ui.tsx`, `BarChart.tsx` and `useLoad`. Delete the unused auth, items, dashboard and settings pages.

## Order of work

| Step | Person A: retrieval | Person B: page safety and demo |
| --- | --- | --- |
| 0. Now | Keys are in `.env` (git-ignored) | Send the organiser questions |
| 1. Pass the local check | Contract, Tavily, fetch, slice, `find`/`inspect`/`open` | Test pages: clean, poisoned, quoted attack, login wall, table |
| 2. First practice run | Inspect the real calls; add `search_url` | Cleaning, warnings, account login |
| 3. Raise the score | Vector + keyword ranking, roles | Trust, dates, `outdated`; then Compare page |
| 4. Finish | Speed and failure handling | `verify` demo, video, write-up |

**Checkpoints (27 Dec, IST):** all benchmark features in by 11:00; engine freeze and **final run by 14:00**; rest for video, write-up and hand-in. We get one final, so don't use it when the window opens tonight.

**Cut in this order if behind:** MCP, Benchmark page, `verify`. Never cut the contract, cleaning, roles or login detection.

## Verification

1. **Unit tests** (below), run on every change.
2. **Official local check:** `MODE=check` must print `Engine smoke check passed.` Unlimited and local; run after every merge. The port must open within 30 s, so load the embedding model before listening.
3. **Official practice runs:** run after each step 2-3 milestone and log the score, tokens and changes. Keep at least 5 of the 20 until the last morning. Keep the resume handle and result URL private.
4. **Our own regression cases:** different pages with the same kinds of problem as the practice tasks. **No hard-coded practice answers, URLs or roles**; finals may use different tasks.
5. **Final:** once, on the frozen commit.

The runner is a Bash script using process groups; if Git Bash on Windows misbehaves, run it in WSL.

## Unit tests

pytest, each written before its code. Saved pages only; Tavily, Gemini and HTTP are faked, so tests are fast, free and repeatable.

| File | Cases |
| --- | --- |
| `test_contract.py` | Valid replies for all three calls; null role and freshness; bad `freshness` rejected; at most 10 results and 200 slices; `why` and warning detail at most 300 characters; trust 0-1; dates `YYYY-MM-DD` or null; replies under size limits; errors use the four allowed codes |
| `test_find.py` | No role makes one search; a role makes at most three; duplicate URLs merged; `source.search_url` skips Tavily; freshness filter; no matches returns `[]`; one failed page doesn't fail the call; deadline returns partial results |
| `test_roles.py` | Three roles give different first results on one fixture set; unseen role works; Gemini timeout or bad JSON uses the fallback; second call uses the cache |
| `test_clean.py` | Removes each hidden-text type (attribute, inline CSS, `<style>`, same colour, zero-size, zero-width); keeps a quoted attack; withholds a live one with a warning; clean page text unchanged |
| `test_slice.py` | Splits on headings; never cuts a sentence; "v. Mukasey, 536 F.3d" doesn't end one; table keeps headers; page without headings; empty page; IDs stable for the same page |
| `test_rank.py` | Exact lot number found by keywords; paraphrase found by vectors; merged ranking beats either alone on a mixed set; other pages' slices never appear |
| `test_open.py` | Returns exactly the slice `inspect` listed; unknown ID gives `not_found`; works after cache expiry; changed page never returns the wrong text |
| `test_trust_dates.py` | First-hand test above copied lists; small blog not buried; superseded page warned `outdated`; future rule not treated as current; unknown date is null |
| `test_auth.py` | Sign-in page with 200 gives `login_required`; supplied account signs in; credentials sent only to that site; never logged or stored; signed-in page not visible without the account |
| `test_fetch.py` | Private addresses blocked, directly and by redirect; oversized page gives `partial`; timeout; 404; non-HTML gives `unsupported` |
| `test_llm.py` | Rate limit moves to the next key; unavailable model moves to the next model; rejected key skipped; everything failing returns the fallback within the time limit; keys never appear in logs or errors |
| `test_verify.py` | Quote is copied verbatim from the page; out-of-range sentence number rejected; Gemini failure gives `unchecked`, never `supported` |

Frontend: `npm run build` for types, plus a browser check of the Compare page's loading, error and empty states.

## Needed from you

1. **For the leaderboard:** participant name, team name, engine name, and the contact email you want sent to the organisers. Needed before the first practice run, not before building. Tavily's free plan has 1,000 credits a month and an open-web `find` with a role uses up to 3.
2. **Ask the organisers:** is an entry without the plugin eligible; exact kickoff and deadline; where to hand in; how `source.search_url` expects queries (otherwise the first practice run should show us).

After approval: save this as the design doc in `docs/superpowers/specs/`, then write the step-by-step build plan starting with `contracts.py`.
