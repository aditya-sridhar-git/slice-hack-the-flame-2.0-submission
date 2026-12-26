type By = "blue" | "orange" | "green" | "white";
type Step = { name: string; text: string; by: string; fill: By; icon: keyof typeof ICONS };

/** Line icons on a 24 by 24 grid. */
const ICONS = {
  think: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9V16h7v-2.1A6 6 0 0 0 12 3z",
  search: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.3 15.3 21 21",
  read: "M12 3v11M7.5 9.5 12 14l4.5-4.5M4 16v4h16v-4",
  clean: "M12 3 4.5 6v5.5c0 4.5 3 7.5 7.5 9.5 4.5-2 7.5-5 7.5-9.5V6zM8.5 11.8l2.6 2.6 4.6-4.8",
  slice: "M4 4h16v4H4zM4 10h10v4H4zM4 16h16v4H4zM17 12h4",
  rank: "M4 6h16M4 12h11M4 18h6",
  decide: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 12.2l2.8 2.8L16 9.6",
  target: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 11.5v1",
  text: "M6 3h9l4 4v14H6zM14.5 3v4.5H19M9 12h7M9 16h7",
};

const KEY: { fill: By; text: string }[] = [
  { fill: "blue", text: "Gemini" },
  { fill: "orange", text: "The live web" },
  { fill: "green", text: "Stored in memory" },
  { fill: "white", text: "Our own code" },
];

const CALLS: { path: string; from: string; to: string; steps: Step[] }[] = [
  {
    path: "/find",
    from: "A question and a role",
    to: "Pages, best first, each with a reason",
    steps: [
      { name: "Understand", text: "Work out what is meant and what this reader needs", by: "Gemini", fill: "blue", icon: "think" },
      { name: "Search", text: "Search the web, filings, court opinions and Wikipedia", by: "Tavily and registers", fill: "orange", icon: "search" },
      { name: "Read", text: "Load the promising pages at the same time", by: "Live websites", fill: "orange", icon: "read" },
      { name: "Clean", text: "Remove hidden text and withhold orders aimed at AI", by: "Python", fill: "white", icon: "clean" },
      { name: "Slice", text: "Cut pages into parts; tables keep their column names", by: "Python", fill: "white", icon: "slice" },
      { name: "Rank", text: "Match by words and by meaning, then merge", by: "FTS5 and sqlite-vec", fill: "green", icon: "rank" },
      { name: "Decide", text: "Put the best page first; rules take over if Gemini fails", by: "Gemini, then rules", fill: "blue", icon: "decide" },
    ],
  },
  {
    path: "/inspect",
    from: "A page and the question",
    to: "Its slices, best first, with sizes and warnings",
    steps: [
      { name: "Rank slices", text: "Search by words and meaning inside this page", by: "FTS5 and sqlite-vec", fill: "green", icon: "rank" },
      { name: "Pick the best", text: "Choose the passages or table rows that answer", by: "Gemini and rules", fill: "blue", icon: "target" },
    ],
  },
  {
    path: "/open",
    from: "A page and a slice ID",
    to: "The text of that slice",
    steps: [{ name: "Look up", text: "Fetch the slice by its ID; no AI rewrites it", by: "Python", fill: "white", icon: "text" }],
  },
];

function Flow({ path, from, to, steps }: (typeof CALLS)[number]) {
  return (
    <section className="call-flow" aria-label={path}>
      <div className="flow-head">
        <h4>{path}</h4>
        <p><strong>In:</strong> {from}</p>
        <p><strong>Out:</strong> {to}</p>
      </div>
      <ol className="flow">
        {steps.map((s) => (
          <li key={s.name}>
            <span className={`node fill-${s.fill}`}><svg viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[s.icon]} /></svg></span>
            <div>
              <strong>{s.name}</strong>
              <p>{s.text}</p>
              <p className="flow-by">{s.by}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

const COLOR: Record<By, string> = { blue: "var(--nb-blue)", orange: "var(--nb-orange)", green: "var(--nb-green)", white: "#FFFFFF" };

function Lines({ x, y, title, lines }: { x: number; y: number; title: string; lines: string[] }) {
  return (
    <text x={x} y={y} textAnchor="middle">
      <tspan className="part-name">{title}</tspan>
      {lines.map((l) => <tspan key={l} x={x} dy={18}>{l}</tspan>)}
    </text>
  );
}

/** A component of the engine, with the two tabs that mark one in UML. */
function Part({ x, fill, title, lines }: { x: number; fill: By; title: string; lines: string[] }) {
  return (
    <g>
      <rect x={x} y={300} width={128} height={104} fill={COLOR[fill]} />
      <path d={`M${x - 8} 316h16v11h-16zM${x - 8} 335h16v11h-16z`} fill="#FFFFFF" />
      <Lines x={x + 66} y={334} title={title} lines={lines} />
    </g>
  );
}

function Cloud({ x, title, lines }: { x: number; title: string; lines: string[] }) {
  return (
    <g>
      <path transform={`translate(${x + 8} 507) scale(0.91)`} d="M30 122a29 29 0 0 1-9-56 32 32 0 0 1 30-42 38 38 0 0 1 66-4 31 31 0 0 1 32 40 32 32 0 0 1-9 62z" fill={COLOR[title === "Gemini" ? "blue" : "orange"]} />
      <Lines x={x + 84} y={562} title={title} lines={lines} />
    </g>
  );
}

function Store({ x, title, lines }: { x: number; title: string; lines: string[] }) {
  return (
    <g>
      <path d={`M${x} 522v84c0 10 31 18 70 18s70-8 70-18v-84`} fill={COLOR.green} />
      <ellipse cx={x + 70} cy={522} rx={70} ry={18} fill={COLOR.green} />
      <Lines x={x + 70} y={564} title={title} lines={lines} />
    </g>
  );
}

function Components() {
  const parts: [By, string, string[]][] = [
    ["blue", "Planner", ["Meaning and", "reader's needs"]],
    ["orange", "Searcher", ["Finds likely", "pages"]],
    ["orange", "Fetcher", ["Loads pages", "in parallel"]],
    ["white", "Cleaner", ["Takes out", "hidden text"]],
    ["white", "Slicer", ["Cuts pages", "into parts"]],
    ["green", "Ranker", ["Words and", "meaning"]],
    ["blue", "Selector", ["Puts the best", "first"]],
  ];
  const at = (i: number) => 40 + i * 164;
  return (
    <svg className="components" viewBox="0 0 1200 700" role="img" aria-labelledby="fig1-title fig1-text">
      <title id="fig1-title">System components</title>
      <desc id="fig1-text">
        An AI agent or the Slice website calls a FastAPI service. It runs seven components in order: planner, searcher, fetcher, cleaner, slicer, ranker and selector.
        The planner and selector use Gemini, the searcher uses Tavily and public registers, and the fetcher reads live websites. The slicer fills a page cache, and the ranker uses search indexes whose vectors come from Gemini.
      </desc>
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="13" markerHeight="13" markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" /></marker>
      </defs>

      <circle cx={428} cy={26} r={5} />
      <path d="M428 31v9M402 40h52v36h-52zM394 52v12M462 52v12M416 54v6M440 54v6" fill="#FFFFFF" />
      <text x={428} y={98} textAnchor="middle" className="part-name">AI agent</text>
      <path d="M734 24h76v52h-76zM734 38h76M742 31h1M750 31h1M758 31h1" fill="#FFFFFF" />
      <text x={772} y={98} textAnchor="middle" className="part-name">Slice website</text>
      {["M428 108v40", "M772 108v40", "M104 406v112", "M268 406v112", "M432 406v112", "M760 406v96", "M924 406v96"].map((d) => (
        <path key={d} className="wire" d={d} markerStart="url(#arrow)" markerEnd="url(#arrow)" />
      ))}
      <text x={600} y={132} textAnchor="middle">JSON over HTTP</text>

      <path d="M330 150h540l28 34-28 34H330l-28-34z" fill="var(--nb-yellow)" />
      <Lines x={600} y={179} title="FastAPI service" lines={["POST /find, /inspect and /open"]} />

      <path className="wire" d="M600 218v32" markerEnd="url(#arrow)" />
      <rect x={14} y={252} width={1172} height={176} rx={10} fill="none" strokeDasharray="8 6" />
      <text x={32} y={279} className="part-name">Slice engine, in Python</text>
      {parts.map(([fill, title, lines], i) => <Part key={title} x={at(i)} fill={fill} title={title} lines={lines} />)}
      {parts.slice(1).map(([, title], i) => <path key={title} className="wire" d={`M${at(i) + 128} 372H${at(i + 1) - 2}`} markerEnd="url(#arrow)" />)}

      <Cloud x={20} title="Gemini" lines={["Language model", "and embeddings"]} />
      <Cloud x={184} title="Search" lines={["Tavily and", "public registers"]} />
      <Cloud x={348} title="Websites" lines={["Original pages", "and PDFs"]} />
      <Store x={690} title="Page cache" lines={["Kept for", "5 minutes"]} />
      <Store x={854} title="Indexes" lines={["SQLite FTS5", "and sqlite-vec"]} />
      <path className="wire" d="M924 668v-42" markerEnd="url(#arrow)" />
      <path className="wire" d="M104 620v48H1088V406" markerEnd="url(#arrow)" />
      <text x={514} y={690} textAnchor="middle">Embeddings for the indexes, and the order of pages and passages</text>
      <text x={268} y={460} dx={12}>Outside services</text>
      <text x={842} y={460} textAnchor="middle">Memory</text>
    </svg>
  );
}

/** How the engine is built and how a question travels through it, following engine/service.py. */
export function Architecture() {
  return (
    <section className="section architecture" id="architecture">
      <h2>System architecture</h2>
      <p>An agent makes three calls. Each one narrows the web down further, from pages to slices to the exact text.</p>
      <div className="row" aria-label="Colours in both figures">
        {KEY.map((k) => <span key={k.text} className="key"><i className={`fill-${k.fill}`} />{k.text}</span>)}
      </div>
      <figure className="figure">
        <figcaption><h3>Figure 1. System components</h3></figcaption>
        <div className="figure-scroll" tabIndex={0} role="group" aria-label="System components diagram"><Components /></div>
      </figure>
      <figure className="figure">
        <figcaption><h3>Figure 2. What happens in each call</h3></figcaption>
        <div className="flows">{CALLS.map((c) => <Flow key={c.path} {...c} />)}</div>
      </figure>
    </section>
  );
}
