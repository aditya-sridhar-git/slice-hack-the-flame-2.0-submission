import { useEffect, useRef, useState, type FormEvent } from "react";
import { Approach } from "./components/Approach";
import { Architecture } from "./components/Architecture";
import { Blockers } from "./components/Blockers";
import { Console } from "./components/Console";
import { PageSlices } from "./components/PageSlices";
import { Score } from "./components/Score";
import { Button, Loading, Notice } from "./components/ui";
import { errorText, find, health } from "./lib/api";
import type { Found } from "./lib/types";

const ROLES = [
  { value: "", label: "Anyone" },
  { value: "finance", label: "Finance" },
  { value: "engineering", label: "Engineering" },
  { value: "security", label: "Security" },
];
const OTHER = "other";
/** Each one shows something a normal search doesn't do. */
const EXAMPLES = [
  { shows: "One row from a long table", query: "2016 Summer Olympics medal table Kenya total medals", role: "", fill: "blue" },
  { shows: "A person the question never names", query: "When was the architect of the Sydney Opera House born?", role: "", fill: "green" },
  { shows: "Prices, because finance is asking", query: "Google Cloud Run production review", role: "finance", fill: "orange" },
  { shows: "Same question, but security is asking", query: "Google Cloud Run production review", role: "security", fill: "red" },
];

type Search = { id: number; query: string; role: string; results?: Found[]; seconds?: number; error?: string };
type Engine = "starting" | "online" | "offline";
const ENGINE: Record<Engine, { text: string; fill: string }> = {
  starting: { text: "Starting the engine", fill: "white" },
  online: { text: "Engine online", fill: "green" },
  offline: { text: "Engine offline", fill: "red" },
};

export function App() {
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState("");
  const [other, setOther] = useState("");
  const [search, setSearch] = useState<Search>();
  const [page, setPage] = useState<Found>();
  const [engine, setEngine] = useState<Engine>("starting");
  const latest = useRef(0);
  const answer = useRef<HTMLDivElement>(null);
  const role = picked === OTHER ? other.trim() : picked;
  const busy = !!search && !search.results && !search.error;

  useEffect(() => {
    health().then((h) => setEngine(h?.ok && h.search && h.gemini_keys > 0 ? "online" : "offline"));
  }, []);

  async function run(q: string, r: string) {
    const text = q.trim();
    if (!text || busy) return;
    const id = ++latest.current;
    const started = performance.now();
    const asked = { id, query: text, role: r };
    setSearch(asked);
    setPage(undefined);
    requestAnimationFrame(() => answer.current?.scrollIntoView({ block: "start" }));
    try {
      const { results } = await find(text, r);
      if (id !== latest.current) return;
      setSearch({ ...asked, results, seconds: (performance.now() - started) / 1000 });
      setPage(results[0]);
      setEngine("online");
    } catch (e) {
      if (id === latest.current) setSearch({ ...asked, error: errorText(e) });
    }
  }

  /** Search with the form filled in to match, so the visitor sees what was asked. */
  function ask(q: string, r: string) {
    if (busy) return;
    setQuery(q);
    if (ROLES.some((x) => x.value === r)) setPicked(r);
    run(q, r);
  }

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <a href="/" className="logo">Slice</a>
          <span>Team opus-magnum</span>
        </div>
        <nav className="row" aria-label="Main">
          <a href="#approach" className="text-link">Our approach</a>
          <a href="#blockers" className="text-link">10 blockers</a>
          <a href="#score" className="text-link">Our score</a>
          <a href="#architecture" className="text-link">How it works</a>
          <a href="#backend" className="text-link">Talk to the backend</a>
          <span role="status" className={`status fill-${ENGINE[engine].fill}`}>{ENGINE[engine].text}</span>
        </nav>
      </header>
      <main>
        <section className="hero fill-yellow">
          <div className="hero-inner">
            <div className="hero-copy">
              <h1>The right slice of the right page.</h1>
              <p>Ask about one country in a medal table, and your AI agent gets that row: 63 tokens instead of a 7,026-token page. Slice reads the live page, keeps its exact words and picks what suits the reader.</p>
            </div>
            <form className="card ask" onSubmit={(e: FormEvent) => { e.preventDefault(); run(query, role); }}>
              <div className="field">
                <label htmlFor="question">Ask the live web anything</label>
                <textarea
                  id="question"
                  className="input"
                  rows={3}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      e.currentTarget.form?.requestSubmit();
                    }
                  }}
                  placeholder="How tall is Mount Everest in the latest survey?"
                  required
                />
              </div>
              <fieldset>
                <legend>Who is asking?</legend>
                <div className="roles">
                  {[...ROLES, { value: OTHER, label: "Someone else" }].map((r) => (
                    <label key={r.label} className="role">
                      <input type="radio" name="role" value={r.value} checked={picked === r.value} onChange={() => setPicked(r.value)} />
                      <span>{r.label}</span>
                    </label>
                  ))}
                </div>
                {picked === OTHER && (
                  <input className="input" aria-label="Their job" placeholder="Disaster relief coordinator" value={other} onChange={(e) => setOther(e.target.value)} autoComplete="off" autoFocus />
                )}
              </fieldset>
              <Button type="submit" busy={busy}>{busy ? "Searching" : "Search"}</Button>
            </form>
          </div>
        </section>

        <section className="section examples" aria-labelledby="examples">
          <h2 id="examples">See what it does differently</h2>
          <ul>
            {EXAMPLES.map((x) => (
              <li key={x.shows}>
                <button type="button" className={`card example fill-${x.fill}`} aria-disabled={busy || undefined} onClick={() => ask(x.query, x.role)}>
                  <strong>{x.shows}</strong>
                  <span>{x.query}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>

        <div ref={answer}>
          {search && (
            <div className="section answer">
              <div className="asked">
                <h2>{search.query}</h2>
                <div className="row">
                  <span>Ask it as</span>
                  <div className="roles">
                    {ROLES.map((r) => (
                      <button key={r.label} type="button" className="role-button" aria-pressed={search.role === r.value} aria-disabled={busy || undefined} onClick={() => search.role !== r.value && ask(search.query, r.value)}>
                        {r.label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
              {busy && <Loading text="Searching the web and reading the pages. This usually takes 5 to 15 seconds." />}
              {search.error && (
                <Notice color="red">
                  <p>{search.error}</p>
                  <Button variant="white" onClick={() => run(search.query, search.role)}>Try again</Button>
                </Notice>
              )}
              {search.results && !search.results.length && (
                <div className="stack">
                  <h3>No page answers this</h3>
                  <p>Name the product, place or year you mean, then search again.</p>
                </div>
              )}
              {search.results && page && (
                <div className="found">
                  <section aria-label="Pages found">
                    <p role="status">{search.results.length} {search.results.length === 1 ? "page" : "pages"} in {search.seconds?.toFixed(1)} seconds{search.role && `, for ${search.role}`}</p>
                    <ol className="pages">
                      {search.results.map((r, i) => (
                        <li key={r.url}>
                          <button type="button" className="page" aria-pressed={r.url === page.url} onClick={() => setPage(r)}>
                            <span className="page-place">{i + 1}</span>
                            <span className="page-about">
                              <strong>{r.title || r.url}</strong>
                              <span>{new URL(r.url).hostname}</span>
                              <span>{r.why}</span>
                            </span>
                          </button>
                        </li>
                      ))}
                    </ol>
                  </section>
                  <PageSlices key={`${search.id} ${page.url}`} page={page} query={search.query} />
                </div>
              )}
            </div>
          )}
        </div>

        <Approach />
        <Blockers />
        <Score />
        <Architecture />
        <Console example={EXAMPLES[0]} />
      </main>
      <footer className="footer"><span>Made for Hack the Flame 2.0 by opus-magnum</span></footer>
    </>
  );
}
