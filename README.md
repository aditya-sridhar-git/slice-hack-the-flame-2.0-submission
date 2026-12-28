# Slice: the right slice of the right page

**A search engine for AI agents. It returns the row, not the page.**

Built by team **opus-magnum** for the TryProduck **"Search for Agents"** track at **Hack the Flame 2.0**.

**Shortlisted into the top 7 at Hack the Flame 2.0.**

**[Try the live app](https://slice-hack-the-flame-20.vercel.app)** · **[Watch the demo video](https://drive.google.com/drive/folders/1peFCJiauokkNcy67j3NJTxHy0rS4ZbeB?usp=sharing)**

| 54 of 55 | 63 tokens, not 7,026 | 298 |
| --- | --- | --- |
| official practice tasks solved, tied for first place on 27 December 2026 | to answer a question about one row of a medal table | automated tests, which need no keys and no network |

![The Slice website, with a search box, a choice of who is asking and four examples](docs/images/home.png)

**Contents:** [The problem](#the-problem) · [See it work](#see-it-work) · [Leaderboard](#leaderboard) · [Our approach](#our-approach) · [The 10 blockers](#the-10-blockers) · [Architecture](#architecture) · [API](#api) · [Run it](#run-it-on-your-computer) · [Deploy it](#put-it-on-vercel) · [Limits](#what-it-doesnt-do-yet)

## The problem

An AI agent that searches the web usually gets ten links or a whole page. It then pays to read thousands of tokens for one fact. Along the way it can trust an outdated page, believe an affiliate list, or obey an instruction hidden in the page. It also gets the same results whether it works for finance or for security.

Slice fixes this inside the search engine, before the text reaches the agent.

## See it work

### One row from a long table

**Question:** 2016 Summer Olympics medal table Kenya total medals

| What the agent could be given | Tokens |
| --- | ---: |
| The whole page | 7,026 |
| The medal table | 815 |
| **What Slice returns: Kenya's row and the column names** | **63** |

![Slice returns Kenya's row: rank 15, 6 gold, 6 silver, 1 bronze, 13 in total](docs/images/answer.png)

### Same question, different reader

**Question:** Google Cloud Run production review

| Who is asking | First result |
| --- | --- |
| Finance | Cloud Run pricing |
| Security | Security design overview |

![The security reader gets Google's security design overview first, with a reason for every result](docs/images/security.png)

### Talk to the real backend

The website has a console where you can edit and send the same three calls an agent makes. Each reply fills in the next request.

![The backend console, showing real requests, replies and timings](docs/images/backend.png)

## Leaderboard

Slice solved **54 of 55** tasks on the [official practice benchmark](https://hack.produck.dev/flame/benchmark/). The organisers' runner sends each task to the engine and grades the answers. On the 55-task set, our score rose from 36 to 54.

**From the official leaderboard**, on 27 December 2026:

<img src="docs/images/leaderboard-original.png" width="560" alt="Official practice leaderboard: Slice by team opus-magnum is ranked joint first with 54 of 55 solved, alongside six other entries">

**On our website**, with one row per team and ours listed first:

![Five teams tied at 54 of 55, with opus-magnum highlighted](docs/images/leaderboard.png)

*Both show part of the leaderboard. All the entries shown are tied.*

## Our approach

| Decision | How it works | Why it's better |
| --- | --- | --- |
| **AI chooses the text. It never writes it.** | Gemini works out what is meant and picks between passages. The passage is copied from the page. | The agent can quote it. A summary could change a number. |
| **We read the page, not a search summary.** | Tavily suggests links. Our own code loads the original page, cleans it and cuts it. | Hidden orders are removed, and tables keep their columns. |
| **Two searches for every slice.** | SQLite FTS5 matches exact words and `sqlite-vec` matches meaning. We merge the two rankings. | Meaning alone blurs names, codes and prices. Words alone miss a page that says it differently. |
| **The reader's job is remembered.** | `/find` is told the role. The engine remembers what that reader needs when `/inspect` follows. | Finance gets the pricing page, then the right table on it. |
| **It keeps working when AI doesn't.** | Gemini keys and models take turns. If all fail, keyword search and our own rules decide. | A rate limit makes an answer less sharp, but doesn't stop the search. |
| **We fixed causes, not questions.** | We looked for the cause behind a miss and wrote a general rule. No practice answers are in the code. | The final uses hidden tasks, so only general rules can help. |

## The 10 blockers

Blockers 1 to 9 come from the problem statement. The tenth is our name for the benchmark's group of questions that need several linked facts.

| # | Blocker | How Slice handles it |
| ---: | --- | --- |
| 1 | The whole page comes back | Cuts pages into slices of about 300 tokens and returns the ones that answer. For long tables, it returns just the rows asked for. |
| 2 | The link doesn't back the claim | Returns the page's own words with their address and date. |
| 3 | Pages can give orders | Removes hidden text, withholds orders aimed at AI and warns the agent. Quoted examples of attacks stay readable. |
| 4 | Locked pages look empty | Spots login pages and says so. Signs in when the request includes an account for that site. |
| 5 | Old pages win | Reads page dates, looks for newer editions and marks pages that say they were replaced. |
| 6 | Spam looks like an answer | Scores trust. Official and first-hand sources rise; paid lists and copied text sink. |
| 7 | Charts and tables get lost | Keeps tables as tables, with column names on every part. Reads chart labels and PDF text. |
| 8 | Every lookup takes the slow road | Reads pages directly and in parallel, without a browser, and keeps them for 5 minutes. |
| 9 | Everyone gets the same results | Searches for what the reader's role needs and orders the pages to match. |
| 10 | The answer is spread over pages | Works out who or what an indirect question means, then finds that subject's own page. |

## Architecture

![System components, and the steps inside find, inspect and open](docs/images/architecture.png)

### What happens in `/find`

1. **Understand.** Gemini works out what is meant and what this reader needs.
2. **Search.** Tavily searches the web. Slice also looks directly in Wikipedia, SEC filings, US court opinions and numbered standards.
3. **Read.** The most promising pages load in parallel.
4. **Clean.** Hidden text is removed, and text that gives orders to AI agents is withheld.
5. **Slice.** Pages are cut at headings and between sentences. Tables keep their column names.
6. **Rank.** Every slice is ranked by words and by meaning. A slice that does well in both rises to the top.
7. **Decide.** Gemini orders the top pages, and our rules check the result.

`/inspect` then ranks the slices of one page, and `/open` returns the text of one slice by its ID.

### Technology

| Part | Built with |
| --- | --- |
| Engine and API | Python, FastAPI, httpx |
| Reading pages | selectolax for HTML, pypdfium2 for PDFs |
| Keyword search | SQLite FTS5 |
| Vector search | `sqlite-vec` with Gemini embeddings |
| Judgement | Gemini |
| Web search | Tavily |
| Website | React, TypeScript, Vite |

### Where things are

```
api/index.py          the engine as one Vercel function
engine/service.py     find, inspect and open
engine/roles.py       what a reader's role changes
engine/search.py      candidate links
engine/fetch.py       loading pages safely, and signing in
engine/clean.py       removing hidden and planted text
engine/slice.py       cutting pages into slices
engine/rank.py        keyword and vector ranking
engine/trust.py       dates, trust and replaced pages
engine/llm.py         rotating Gemini keys and models
engine/tests/         automated tests
bench/                benchmark runner and checking tools
src/                  the website
```

## API

Slice follows the benchmark's `agent-search/1` contract. All three calls are `POST` with JSON.

| Call | Question it answers | Returns |
| --- | --- | --- |
| `/find` | Which pages answer this, for this reader? | Up to 10 pages with title, date, trust and a reason |
| `/inspect` | Which parts does this page have? | Slices, best first, with their size and any warnings |
| `/open` | What exactly does this part say? | The text of one slice |

**1. Find the page**

```json
{ "contract": "agent-search/1", "query": "2016 Summer Olympics medal table Kenya total medals", "role": null }
```

```json
{ "results": [ {
  "url": "https://en.wikipedia.org/wiki/2016_Summer_Olympics_medal_table",
  "title": "2016 Summer Olympics medal table - Wikipedia",
  "date": "2026-12-01",
  "trust": 0.6,
  "why": "It provides the complete 2016 Summer Olympics medal table showing Kenya's total medals."
} ] }
```

**2. Inspect it.** Send `url` and `query`. The first slice in the reply is the best one: `dd80315546~14`, 63 tokens.

**3. Open the slice.** Send `url` and `slice_id`. The `content` in the reply is:

```
| Rank | NOC | Gold | Silver | Bronze | Total |
| --- | --- | --- | --- | --- | --- |
| 15 | Kenya | 6 | 6 | 1 | 13 |
```

**Optional fields**

| Field | Used in | Meaning |
| --- | --- | --- |
| `role` | `/find` | Any job in plain words, such as `"disaster relief coordinator"` |
| `freshness` | `/find` | `{"max_age_days": 30}` leaves out pages known to be older |
| `source` | `/find` | `{"search_url": "..."}` searches one site instead of the web |
| `account` | all calls | A login for a site that needs one |

**Warnings** tell the agent what to be careful about: `login_required`, `not_found`, `outdated`, `injection`, `partial` and `other`. Errors use `unsupported`, `blocked`, `not_found` or `internal`.

## Run it on your computer

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), Node 22 or newer, a [Tavily](https://tavily.com) key and at least one [Gemini](https://aistudio.google.com) key.

```sh
cp .env.example .env      # then fill in the keys
uv sync
npm install
```

Start the engine and the site in two terminals:

```sh
uv run uvicorn api.index:app --port 8787
npm run dev
```

Open http://localhost:5173, or call the engine directly:

```sh
curl -X POST http://127.0.0.1:8787/find -H "Content-Type: application/json" \
  -d '{"contract": "agent-search/1", "query": "Google Cloud Run production review", "role": "security"}'
```

Run the tests:

```sh
uv run pytest -q
```

## Put it on Vercel

`vercel.json` holds all the settings: the site is served as static files and `api/index.py` runs the engine.

1. On [vercel.com/new](https://vercel.com/new), import this repository. Leave the build settings as they are.
2. Under Environment Variables, add the names from `.env.example` with your values. You can paste a whole `.env` file at once.
3. Deploy, then open `/health` on the new address. It shows whether the keys arrived, without showing them.

Anyone with the address can use your search and Gemini allowance. `api/index.py` allows each visitor 10 searches a minute on each running copy of the engine. Use separate keys for the public site, and add a rate limit under Firewall in Vercel if you share the address widely.

## What it doesn't do yet

- It doesn't check an agent's finished answer against the page.
- It doesn't watch pages and report changes.
- It doesn't run a full browser, so a page that only appears with JavaScript may be read through Tavily's text copy. The agent is warned when that happens.
- A new search usually takes 5 to 15 seconds, because pages are read live.

---

Made by team **opus-magnum** for the TryProduck "Search for Agents" track, Hack the Flame 2.0.
