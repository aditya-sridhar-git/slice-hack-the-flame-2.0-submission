type Step = { name: string; text: string; by: string; fill: "blue" | "orange" | "green" | "white" };

const KEY = [
  { fill: "blue", text: "Gemini" },
  { fill: "orange", text: "The live web" },
  { fill: "green", text: "Search indexes" },
  { fill: "white", text: "Our own code" },
];

const LANES: { path: string; asks: string; steps: Step[]; gives: string }[] = [
  {
    path: "/find",
    asks: "Which pages answer this?",
    steps: [
      { name: "Understand", text: "Work out who or what is meant, and what this reader needs.", by: "Gemini", fill: "blue" },
      { name: "Search", text: "Search the web, and look up filings, court opinions and Wikipedia directly.", by: "Tavily and public registers", fill: "orange" },
      { name: "Read", text: "Load the most promising pages, all at the same time.", by: "Live websites", fill: "orange" },
      { name: "Clean", text: "Remove hidden text. Withhold orders aimed at AI agents.", by: "Python", fill: "white" },
      { name: "Slice", text: "Cut each page into small parts. Tables keep their column names.", by: "Python", fill: "white" },
      { name: "Rank", text: "Match by exact words and by meaning, then merge both lists.", by: "SQLite FTS5 and sqlite-vec", fill: "green" },
      { name: "Decide", text: "Put the best page for this reader first. Rules take over if Gemini fails.", by: "Gemini, then our rules", fill: "blue" },
    ],
    gives: "Pages, best first, each with a reason",
  },
  {
    path: "/inspect",
    asks: "Which part of the page?",
    steps: [
      { name: "Rank its slices", text: "The same word and meaning search, on this one page.", by: "SQLite FTS5 and sqlite-vec", fill: "green" },
      { name: "Pick the best", text: "Choose the passages that answer, or just the table rows asked for.", by: "Gemini and our rules", fill: "blue" },
    ],
    gives: "Slices with sizes, plus warnings",
  },
  {
    path: "/open",
    asks: "What does it say?",
    steps: [{ name: "Look up the slice", text: "Fetch it by its ID. No AI rewrites the text.", by: "Python", fill: "white" }],
    gives: "The text of that slice",
  },
];

function Lane({ path, asks, steps, gives }: (typeof LANES)[number]) {
  return (
    <section className="lane" aria-label={path}>
      <div className="lane-head">
        <h3>{path}</h3>
        <p>{asks}</p>
      </div>
      <ol className="flow">
        {steps.map((s) => (
          <li key={s.name} className={`step fill-${s.fill}`}>
            <strong>{s.name}</strong>
            <span>{s.text}</span>
            <span className="step-by">{s.by}</span>
          </li>
        ))}
      </ol>
      <p className="gives"><strong>Agent gets</strong> {gives}</p>
    </section>
  );
}

/** How a question travels through the engine, following engine/service.py. */
export function Architecture() {
  const [find, ...rest] = LANES;
  return (
    <section className="section architecture" id="architecture">
      <h2>How the engine works</h2>
      <p>An agent makes three calls. Each one narrows the web down further, from pages to slices to the exact text.</p>
      <div className="row" aria-label="Who does each step">
        {KEY.map((k) => <span key={k.text} className="key"><i className={`fill-${k.fill}`} />{k.text}</span>)}
      </div>
      <div className="diagram">
        <p className="band fill-yellow"><strong>AI agent, or this website</strong><span>Sends a question and the reader's role to our FastAPI server</span></p>
        <Lane {...find} />
        <p className="band fill-yellow"><strong>Page memory</strong><span>Pages stay cleaned and sliced for 5 minutes, so the next two calls are fast</span></p>
        <div className="lanes">{rest.map((l) => <Lane key={l.path} {...l} />)}</div>
      </div>
    </section>
  );
}
