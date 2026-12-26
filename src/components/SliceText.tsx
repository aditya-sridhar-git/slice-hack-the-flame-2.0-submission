const cells = (line: string) =>
  line.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
const isRule = (line: string) => /^\|(\s*:?-+:?\s*\|)+\s*$/.test(line.trim());

function Table({ lines }: { lines: string[] }) {
  const headed = lines.length > 1 && isRule(lines[1]);
  const body = lines.filter((l, i) => !isRule(l) && !(headed && i === 0));
  return (
    <div className="table" tabIndex={0} role="region" aria-label="Table">
      <table>
        {headed && <thead><tr>{cells(lines[0]).map((c, i) => <th key={i} scope="col">{c}</th>)}</tr></thead>}
        <tbody>{body.map((l, i) => <tr key={i}>{cells(l).map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

/** The text of a slice exactly as the engine returns it, with its tables drawn as tables. */
export function SliceText({ text }: { text: string }) {
  const blocks: { table: boolean; lines: string[] }[] = [];
  for (const line of text.split("\n")) {
    const table = line.trimStart().startsWith("|");
    const last = blocks[blocks.length - 1];
    if (last?.table === table) last.lines.push(line);
    else blocks.push({ table, lines: [line] });
  }
  return (
    <div className="slice-text">
      {blocks.map((b, i) => (b.table ? <Table key={i} lines={b.lines} /> : b.lines.join("").trim() && <p key={i}>{b.lines.join("\n").trim()}</p>))}
    </div>
  );
}
