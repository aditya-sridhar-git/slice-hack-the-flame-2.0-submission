/** Measured on the engine on 27 December 2026 with the first example question. */
const CUTS = [
  { label: "The whole page", tokens: 7026, fill: "white" },
  { label: "The medal table", tokens: 815, fill: "orange" },
  { label: "Kenya's row, what Slice returns", tokens: 63, fill: "red" },
];

const CHOICES = [
  {
    title: "AI chooses the text. It never writes it.",
    how: "Gemini works out what is meant and picks between passages. The passage itself is copied from the page.",
    why: "The agent can quote it. A summary could change a number, and nobody would notice.",
  },
  {
    title: "We read the page, not a search summary",
    how: "Tavily suggests links. Our own code loads the original page, then cleans and cuts it. Tavily's copy is only a backup for sites that block us, and the agent is told.",
    why: "Hidden orders are removed before the agent sees them, and tables arrive with their columns intact.",
  },
  {
    title: "Two searches for every slice",
    how: "SQLite matches the exact words, sqlite-vec matches the meaning, and we merge both lists.",
    why: "Meaning alone blurs codes, names and prices. Words alone miss a page that says it differently.",
  },
  {
    title: "The reader's job is remembered",
    how: "Only /find is told who is asking. The engine keeps that need for the same page and question, and /inspect uses it.",
    why: "Finance gets the pricing page, and then the right price table on it.",
  },
  {
    title: "It keeps working when AI doesn't",
    how: "Six Gemini keys and several models take turns. If all fail, keyword search and our own rules decide.",
    why: "A rate limit makes an answer less sharp, but it doesn't stop the search.",
  },
  {
    title: "We fixed causes, not questions",
    how: "We looked for the cause behind each miss and wrote a general rule for it. That took us from 36 to 54 of the 55 tasks, with no practice answers in the code.",
    why: "The final uses hidden tasks, so only general rules can help there.",
  },
];

/** The decisions behind the engine, each with its reason. */
export function Approach() {
  return (
    <section className="section approach" id="approach">
      <h2>We return the row, not the page</h2>
      <p className="approach-lead">
        Most search tools stop at the page and leave the agent to dig. We kept cutting. Ask how many medals Kenya won in 2016, and this is how much the agent has to read:
      </p>
      <ul className="cuts">
        {CUTS.map((c) => (
          <li key={c.label}>
            <p><strong>{c.label}</strong> <span>{c.tokens.toLocaleString("en")} tokens</span></p>
            <div className={`cut fill-${c.fill}`} style={{ width: `${(100 * c.tokens) / CUTS[0].tokens}%` }} aria-hidden="true" />
          </li>
        ))}
      </ul>
      <h3 className="approach-title">Six decisions behind our 54 of 55</h3>
      <ul className="choices">
        {CHOICES.map((c) => (
          <li key={c.title}>
            <h4>{c.title}</h4>
            <p>{c.how}</p>
            <p><strong>Why it's better:</strong> {c.why}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
