import { useState } from "react";

type Props = { title: string; unit: string; data: { label: string; value: number }[] };

/** One series, so one colour and no legend. The table holds the same numbers. */
export function BarChart({ title, unit, data }: Props) {
  const [active, setActive] = useState<number | null>(null);
  const max = Math.max(...data.map((d) => d.value), 1);
  const peak = data.findIndex((d) => d.value === max);
  return (
    <figure className="chart">
      <figcaption><h2>{title}</h2></figcaption>
      <div className="chart-plot" role="group" aria-label={title}>
        {data.map((d, i) => (
          <button
            type="button"
            key={d.label}
            className="chart-col"
            onPointerEnter={() => setActive(i)}
            onPointerLeave={() => setActive(null)}
            onFocus={() => setActive(i)}
            onBlur={() => setActive(null)}
          >
            <span className="sr-only">{d.label}: {d.value} {unit}</span>
            <span className="chart-track" aria-hidden="true">
              <span className="chart-bar" style={{ height: `${(d.value / max) * 100}%` }}>
                {active === i ? (
                  <span className="chart-tip">{d.value} {unit}</span>
                ) : (
                  active === null && i === peak && <span className="chart-value">{d.value}</span>
                )}
              </span>
            </span>
            <span className="chart-label" aria-hidden="true">{d.label}</span>
          </button>
        ))}
      </div>
      <details>
        <summary>Show as a table</summary>
        <table>
          <thead><tr><th scope="col">Day</th><th scope="col">Count</th></tr></thead>
          <tbody>{data.map((d) => <tr key={d.label}><td>{d.label}</td><td>{d.value}</td></tr>)}</tbody>
        </table>
      </details>
    </figure>
  );
}
