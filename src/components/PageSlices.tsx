import { useEffect, useId, useState } from "react";
import { errorText, inspect, open, pageTokens } from "../lib/api";
import type { Found, Opened, Outline } from "../lib/types";
import { SliceText } from "./SliceText";
import { Button, Loading, Notice } from "./ui";

const WARNING: Record<string, string> = {
  injection: "This page tried to give orders",
  outdated: "This page is out of date",
  login_required: "This page needs an account",
  not_found: "This page is missing",
  partial: "Only part of this page could be read",
};
const day = (d: string) => new Date(`${d}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** One page, cut into slices, with the best one pulled out. Give it a new `key` for another page or question. */
export function PageSlices({ page, query }: { page: Found; query: string }) {
  const [outline, setOutline] = useState<Outline>();
  const [chosen, setChosen] = useState<string>();
  const [texts, setTexts] = useState<Record<string, Opened>>({});
  const [error, setError] = useState<string>();
  const [attempt, setAttempt] = useState(0);
  const [whole, setWhole] = useState<number | null>(null);
  const id = useId();

  useEffect(() => {
    let current = true;
    setError(undefined);
    inspect(page.url, query).then(
      (o) => {
        if (!current) return;
        setOutline(o);
        setChosen(o.outline[0]?.slice_id);
        pageTokens(page.url).then((n) => current && setWhole(n));
      },
      (e) => current && setError(errorText(e)),
    );
    return () => {
      current = false;
    };
  }, [attempt]);

  useEffect(() => {
    if (!chosen) return;
    if (texts[chosen]) return;
    let current = true;
    setError(undefined);
    open(page.url, chosen).then(
      (o) => current && setTexts((t) => ({ ...t, [chosen]: o })),
      (e) => current && setError(errorText(e)),
    );
    return () => {
      current = false;
    };
  }, [chosen, attempt]);

  const size = outline?.outline.find((s) => s.slice_id === chosen)?.tokens;
  const warnings = outline?.warnings.filter((w) => w.code !== "other") ?? [];
  const failure = error && (
    <Notice color="red">
      <p>{error}</p>
      <Button variant="white" onClick={() => setAttempt((n) => n + 1)}>Try again</Button>
    </Notice>
  );
  return (
    <section className="stack" aria-label="The page, cut into slices">
      <div>
        <h2><a className="text-link" href={page.url} target="_blank" rel="noopener noreferrer">{page.title || page.url}</a></h2>
        <p>{new URL(page.url).hostname}{page.date && `, ${day(page.date)}`}</p>
      </div>
      {warnings.map((w) => (
        <Notice key={w.code + w.detail}><p><strong>{WARNING[w.code] ?? "Take care with this page"}.</strong> {w.detail}</p></Notice>
      ))}
      {whole && size && size < whole && (
        <div className="saving">
          <p>Your agent reads <strong>{size.toLocaleString("en")} tokens</strong> instead of the whole page's {whole.toLocaleString("en")}.</p>
          <div className="saving-page" aria-hidden="true"><div className="saving-slice" style={{ width: `${(100 * size) / whole}%` }} /></div>
        </div>
      )}
      {!outline && (failure || <Loading text="Cutting the page into slices" rows={4} />)}
      {outline && !outline.outline.length && <p>There is no text to show from this page.</p>}
      {outline && outline.outline.length > 0 && (
        <ol className="slices">
          {outline.outline.map((s, i) => {
            const isOpen = s.slice_id === chosen;
            return (
              <li key={s.slice_id} className={isOpen ? "slice slice-open" : "slice"}>
                <button
                  type="button"
                  className="slice-head"
                  // A longer slice makes a thicker layer.
                  style={isOpen ? undefined : { minHeight: `${Math.min(7, Math.max(3.25, s.tokens / 90))}rem` }}
                  aria-expanded={isOpen}
                  aria-controls={isOpen ? `${id}-${i}` : undefined}
                  onClick={() => setChosen(s.slice_id)}
                >
                  <span>{s.title}</span>
                  <span className="slice-size">{s.tokens.toLocaleString("en")} tokens</span>
                </button>
                {isOpen && (
                  <div id={`${id}-${i}`} className="slice-body">
                    {texts[s.slice_id] ? <SliceText text={texts[s.slice_id].content} /> : failure || <p role="status">Opening this slice</p>}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
