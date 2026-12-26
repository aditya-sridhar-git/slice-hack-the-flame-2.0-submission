/** Blockers 1 to 9 come from the hackathon's problem statement, 10 from its benchmark. Claims follow the code in engine/. */
const BLOCKERS: { name: string; problem: string; answer: string; limit?: string; part: string }[] = [
  { name: "The whole page comes back", problem: "One fact costs the agent a 40,000-token page.", answer: "Cuts each page into slices of about 300 tokens and returns the ones that answer. For a long table, it returns just the rows asked for.", part: "Slicer" },
  { name: "The link doesn't back the claim", problem: "Agents cite pages that never say what they claim.", answer: "Returns the page's own words with their address and date, so the agent can quote its source.", limit: "It doesn't check the agent's finished answer.", part: "/open" },
  { name: "Pages can give orders", problem: "Hidden text can tell the agent what to do.", answer: "Removes hidden text, withholds orders aimed at AI and warns the agent. Quoted examples of attacks stay readable.", part: "Cleaner" },
  { name: "Locked pages look empty", problem: "Behind a login, the agent gets a blank page that seems fine.", answer: "Spots login pages and says so. It signs in when the request includes an account for that site.", part: "Fetcher" },
  { name: "Old pages win", problem: "An outdated page ranks above the current one.", answer: "Reads each page's date, looks for newer editions, and marks pages that say they were replaced.", part: "Ranker" },
  { name: "Spam looks like an answer", problem: "Affiliate lists outrank people who really know.", answer: "Scores trust. Official and first-hand sources rise, while paid lists and copied text sink.", part: "Ranker" },
  { name: "Charts and tables get lost", problem: "Plain text destroys tables, charts and PDF columns.", answer: "Keeps tables as tables, with column names on every part. It also reads chart labels and PDF text.", part: "Slicer" },
  { name: "Every lookup takes the slow road", problem: "Easy questions wait for a full browser.", answer: "Reads pages directly and in parallel, without a browser, and keeps them for 5 minutes.", limit: "It doesn't watch pages for changes.", part: "Fetcher" },
  { name: "Everyone gets the same results", problem: "The same words mean different things to different jobs.", answer: "Takes the reader's role, searches for what that role needs and orders the pages to match.", part: "Planner" },
  { name: "The answer is spread over pages", problem: "One question needs several facts, linked together.", answer: "Works out who or what an indirect question means, then finds that subject's own page.", part: "Planner" },
];

export function Blockers() {
  return (
    <section className="section blockers" id="blockers">
      <h2>10 blockers, and how Slice handles them</h2>
      <p>The hackathon describes what stops agents from searching well. This is our answer to each one.</p>
      <ol>
        {BLOCKERS.map((b, i) => (
          <li key={b.name}>
            <span className="blocker-number" aria-hidden="true">{i + 1}</span>
            <div className="blocker-problem">
              <h3>{b.name}</h3>
              <p>{b.problem}</p>
            </div>
            <div className="blocker-answer">
              <p>{b.answer}</p>
              {b.limit && <p><strong>Not yet:</strong> {b.limit}</p>}
            </div>
            <p className="blocker-part"><span>Handled by</span> <strong>{b.part}</strong></p>
          </li>
        ))}
      </ol>
    </section>
  );
}
