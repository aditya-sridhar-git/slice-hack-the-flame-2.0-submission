# Slice

**The right slice of the right page.** Slice is a search engine for AI agents. It finds the page, cuts it into passages and returns only the one that answers, chosen for whoever is asking.

Made for Hack the Flame 2.0 by team opus-magnum. Best practice score: 54 of 55 tasks.

## What it does

An agent that searches the web usually gets ten links or a whole page, and pays for every token of it. Slice answers in three small calls:

| Call | Question it answers | Returns |
| --- | --- | --- |
| `POST /find` | Which pages answer this, for this reader? | Up to 10 pages with title, date, trust and the reason for each |
| `POST /inspect` | Which parts does this page have? | The page's slices, best first, with their size and any warnings |
| `POST /open` | What exactly does this part say? | The text of one slice |

- **Same question, different reader.** Ask about a cloud plan as finance and the price list comes first. Ask as security and you get how customers are kept apart.
- **Small answers.** For one country in a medal table, it returns that row and the column names instead of the whole table.
- **Safe to read.** Hidden text is removed. Text that gives orders to AI agents is withheld, and the agent is told so.
- **Honest about pages.** It warns when a page is out of date, needs an account or could only be read in part.
- **Nothing to index first.** Pages are read live for each question.

## How it works

```
find    -> work out what is meant -> search -> load pages -> clean -> slice -> rank -> put the best page first
inspect -> load the page -> rank its slices -> best passages first, plus warnings
open    -> the exact slice, by its ID
```

- **Search:** Tavily, plus direct lookups in Wikipedia, SEC filings, US court opinions and numbered standards.
- **Ranking:** keyword search (SQLite FTS5) and vector search (`sqlite-vec` with Gemini embeddings), merged.
- **Judgement:** Gemini works out what an indirect question means and orders the top pages. If it is slow or unavailable, plain rules take over.
- **Engine:** Python and FastAPI, in `engine/`. **Site:** React and Vite, in `src/`.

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

`role` is any job in plain words, or `null`. Run the tests with `uv run pytest -q`; they need no keys and no network.

## Put it on Vercel

`vercel.json` holds all the settings: the site is served as static files and `api/index.py` runs the engine.

1. On [vercel.com/new](https://vercel.com/new), import this repository. Leave the build settings as they are.
2. Under Environment Variables, add the names from `.env.example` with your values. You can paste a whole `.env` file at once.
3. Deploy, then open `/health` on the new address. It shows whether the keys arrived, without showing them.

Anyone with the address can use your search and Gemini allowance. `api/index.py` allows each visitor 10 searches a minute on each running copy of the engine. Use separate keys for the public site, and add a rate limit under Firewall in Vercel if you share the address widely.
