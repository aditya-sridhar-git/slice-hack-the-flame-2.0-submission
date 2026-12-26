import { useEffect, useState } from "react";
import { onCall, parse, send, toBody } from "../lib/api";
import type { Call, Path } from "../lib/types";
import { Button } from "./ui";

const CALLS: { path: Path; text: string; waiting?: string }[] = [
  { path: "/find", text: "Which pages answer this, for this reader?" },
  { path: "/inspect", text: "Which slices does the page have? The best one comes first.", waiting: "Send /find first. Its best page is filled in here." },
  { path: "/open", text: "Give me the exact text of one slice.", waiting: "Send /inspect first. The best slice is filled in here." },
];

/** The real requests behind the page, which visitors can change and send themselves. */
export function Console({ example }: { example: { query: string; role: string } }) {
  const [calls, setCalls] = useState<Partial<Record<Path, Call>>>({
    "/find": { path: "/find", body: toBody({ query: example.query, role: example.role || null }) },
  });
  const [sending, setSending] = useState<Partial<Record<Path, boolean>>>({});

  useEffect(
    () =>
      onCall((call) => {
        const over = call.reply !== undefined;
        setSending((s) => ({ ...s, [call.path]: !over }));
        setCalls((all) => {
          const next = { ...all, [call.path]: call };
          if (!over) return next;
          // Each reply holds what the next call needs.
          const asked = parse(call.body);
          const got = parse(call.reply);
          if (call.path === "/find" && got?.results?.[0]) {
            next["/inspect"] = { path: "/inspect", body: toBody({ url: got.results[0].url, query: asked?.query }) };
            delete next["/open"];
          }
          if (call.path === "/inspect" && got?.outline?.[0]) {
            next["/open"] = { path: "/open", body: toBody({ url: asked?.url, slice_id: got.outline[0].slice_id }) };
          }
          return next;
        });
      }),
    [],
  );

  return (
    <section className="section" id="backend">
      <h2>Talk to the backend yourself</h2>
      <p>These are the real calls behind the search, in the order an agent makes them. Change any request and send it.</p>
      <ol className="calls">
        {CALLS.map(({ path, text, waiting }) => {
          const call = calls[path];
          const busy = !!sending[path];
          const reply = parse(call?.reply);
          const broken = !!call && parse(call.body) === null;
          return (
            <li key={path}>
              <div className="call-request">
                <h3>POST {path}</h3>
                <p>{text}</p>
                {call ? (
                  <>
                    <textarea
                      className="input code"
                      aria-label={`Request for ${path}`}
                      rows={call.body.split("\n").length + 1}
                      spellCheck={false}
                      aria-invalid={broken || undefined}
                      value={call.body}
                      onChange={(e) => setCalls((all) => ({ ...all, [path]: { ...call, body: e.target.value } }))}
                    />
                    {broken
                      ? <p role="alert" className="call-status fill-red">This isn't valid JSON yet. Check the quotes, commas and brackets.</p>
                      : <Button busy={busy} onClick={() => send(path, call.body)}>{busy ? "Sending" : `Send ${path}`}</Button>}
                  </>
                ) : (
                  <p className="call-empty">{waiting}</p>
                )}
              </div>
              <div className="call-reply" aria-live="polite">
                {call?.reply !== undefined && !busy ? (
                  <>
                    <p className={`call-status fill-${call.status === 200 && !reply?.error ? "green" : "red"}`}>
                      {call.status ? `Status ${call.status}` : "No answer"} in {((call.ms ?? 0) / 1000).toFixed(2)} seconds
                    </p>
                    <pre tabIndex={0} aria-label={`Reply from ${path}`}>{reply ? JSON.stringify(reply, null, 2) : call.reply || "The engine can't be reached."}</pre>
                  </>
                ) : (
                  <p className="call-empty">{busy ? "Waiting for the engine" : "The reply appears here."}</p>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
