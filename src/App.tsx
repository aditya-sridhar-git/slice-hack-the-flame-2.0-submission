import { useEffect, useRef, useState, type FormEvent } from "react";
import { AgentCalls } from "./components/AgentCalls";
import { Flame } from "./components/Flame";
import { PageSlices } from "./components/PageSlices";
import { Button, Loading, Notice } from "./components/ui";
import { errorText, find, wake } from "./lib/api";
import type { Found } from "./lib/types";

const ROLES = [
  { value: "", label: "Anyone" },
  { value: "finance", label: "Finance" },
  { value: "engineering", label: "Engineering" },
  { value: "security", label: "Security" },
];
const OTHER = "other";
const EXAMPLES = [
  { query: "Vercel Pro plan", role: "finance" },
  { query: "Vercel Pro plan", role: "security" },
  { query: "2016 Summer Olympics medal table Kenya total medals", role: "" },
];

type Search = { id: number; query: string; role: string; results?: Found[]; seconds?: number; error?: string };

export function App() {
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState("");
  const [other, setOther] = useState("");
  const [search, setSearch] = useState<Search>();
  const [page, setPage] = useState<Found>();
  const [sliceId, setSliceId] = useState("");
  const latest = useRef(0);
  const answer = useRef<HTMLDivElement>(null);
  const role = picked === OTHER ? other.trim() : picked;
  const busy = !!search && !search.results && !search.error;

  useEffect(wake, []);

  async function run(q: string, r: string) {
    const text = q.trim();
    if (!text || busy) return;
    const id = ++latest.current;
    const started = performance.now();
    const asked = { id, query: text, role: r };
    setSearch(asked);
    setPage(undefined);
    setSliceId("");
    requestAnimationFrame(() => answer.current?.scrollIntoView({ block: "start" }));
    try {
      const { results } = await find(text, r);
      if (id !== latest.current) return;
      setSearch({ ...asked, results, seconds: (performance.now() - started) / 1000 });
      setPage(results[0]);
    } catch (e) {
      if (id === latest.current) setSearch({ ...asked, error: errorText(e) });
    }
  }

  function example(q: string, r: string) {
    setQuery(q);
    setPicked(r);
    run(q, r);
  }

  return (
    <>
      <header className="topbar">
        <a href="/" className="logo">Slice</a>
        <a href="#agents" className="text-link">Use it from an agent</a>
      </header>
      <main>
        <section className="hero fill-yellow">
          <div className="hero-inner">
            <div className="hero-copy">
              <h1>The right slice of the right page.</h1>
              <p>Slice is a search engine for AI agents. It reads the pages, cuts them into slices and returns only the one that answers, chosen for whoever is asking.</p>
              <form className="ask" onSubmit={(e: FormEvent) => { e.preventDefault(); run(query, role); }}>
                <label htmlFor="question">Question</label>
                <div className="ask-row">
                  <input id="question" className="input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Vercel Pro plan" required autoComplete="off" />
                  <Button type="submit" busy={busy}>{busy ? "Searching" : "Search"}</Button>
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
              </form>
            </div>
            <Flame />
          </div>
        </section>

        <div ref={answer} className="section answer">
          {!search && (
            <div className="stack">
              <h2>Try one</h2>
              <div className="row">
                {EXAMPLES.map((x) => (
                  <Button key={x.query + x.role} variant="white" onClick={() => example(x.query, x.role)}>
                    {x.query}{x.role && `, for ${x.role}`}
                  </Button>
                ))}
              </div>
            </div>
          )}
          {busy && <Loading text="Searching and reading the pages. This usually takes 5 to 15 seconds." />}
          {search?.error && (
            <Notice color="red">
              <p>{search.error}</p>
              <Button variant="white" onClick={() => run(search.query, search.role)}>Try again</Button>
            </Notice>
          )}
          {search?.results && !search.results.length && (
            <div className="stack">
              <h2>No page answers this</h2>
              <p>Name the product, place or year you mean, then search again.</p>
            </div>
          )}
          {search?.results && page && (
            <div className="found">
              <section aria-label="Pages found">
                <p role="status">{search.results.length} {search.results.length === 1 ? "page" : "pages"} in {search.seconds?.toFixed(1)} seconds{search.role && `, for ${search.role}`}</p>
                <ol className="pages">
                  {search.results.map((r, i) => (
                    <li key={r.url}>
                      <button type="button" className="page" aria-pressed={r.url === page.url} onClick={() => { setPage(r); setSliceId(""); }}>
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
              <PageSlices key={`${search.id} ${page.url}`} page={page} query={search.query} onOpen={setSliceId} />
            </div>
          )}
        </div>

        <AgentCalls
          query={search?.query ?? "Vercel Pro plan"}
          role={search ? search.role : "finance"}
          url={page?.url ?? "the url of a page that /find returned"}
          sliceId={sliceId || "a slice_id that /inspect returned"}
        />
      </main>
      <footer className="footer"><span>Made for Hack the Flame 2.0 by opus-magnum</span></footer>
    </>
  );
}
