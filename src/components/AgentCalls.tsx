type Props = { query: string; role: string; url: string; sliceId: string };

/** The three requests behind the search on this page, ready to copy. */
export function AgentCalls({ query, role, url, sliceId }: Props) {
  const calls = [
    { path: "/find", text: "Which pages answer this, for this reader?", body: { query, role: role || null } },
    { path: "/inspect", text: "Which slices does the page have? The best one comes first.", body: { url, query } },
    { path: "/open", text: "Give me the exact text of one slice.", body: { url, slice_id: sliceId } },
  ];
  return (
    <section className="section" id="agents">
      <h2>Use it from an agent</h2>
      <p>Your agent makes three calls. These are the ones behind the search above.</p>
      <ol className="calls">
        {calls.map((c) => (
          <li key={c.path}>
            <div>
              <h3>{c.path}</h3>
              <p>{c.text}</p>
            </div>
            <pre tabIndex={0}>{`POST ${window.location.origin}${c.path}\n${JSON.stringify({ contract: "agent-search/1", ...c.body }, null, 2)}`}</pre>
          </li>
        ))}
      </ol>
    </section>
  );
}
