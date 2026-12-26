const TASKS = 55;
const SOLVED = 54;
const US = "opus-magnum";
/** Teams tied on the practice leaderboard, in its order; a team with several entries is listed once. */
const TEAMS = ["Schrodinger's Cats", "Quantyx", "Python Patakas", "Team Slay", US];

/** Our best practice result on the official benchmark, beside the teams we tie with. */
export function Score() {
  return (
    <section className="section score" id="score">
      <div className="stack">
        <h2>{SOLVED} of {TASKS} benchmark tasks solved</h2>
        <p>That ties our team, {US}, for first place on the Hack the Flame 2.0 practice leaderboard, as of 27 December 2026.</p>
        <p>The organisers' runner sends each task to our engine and grades the answers.</p>
        <a className="text-link" href="https://hack.produck.dev/flame/benchmark/" target="_blank" rel="noreferrer">See the benchmark</a>
      </div>
      <table className="board">
        <caption>From the practice leaderboard</caption>
        <thead><tr><th scope="col">Team</th><th scope="col">Solved</th></tr></thead>
        <tbody>
          {TEAMS.map((team) => (
            <tr key={team} className={team === US ? "fill-yellow" : undefined}>
              <th scope="row">{team}</th>
              <td>
                {SOLVED} of {TASKS}
                <div className="board-bar" aria-hidden="true"><div className="fill-orange" style={{ width: `${(100 * SOLVED) / TASKS}%` }} /></div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
