import type { Call, Found, Health, Opened, Outline, Path } from "./types";

/** The only file that talks to the engine. In development, Vite passes these calls on to port 8787. */
const listeners = new Set<(call: Call) => void>();
/** Hear about every call, so the page can show the real requests and replies. */
export function onCall(listener: (call: Call) => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export const toBody = (fields: object) => JSON.stringify({ contract: "agent-search/1", ...fields }, null, 2);

/** Send a request body exactly as written. Fails only if the engine can't be reached. */
export async function send(path: Path, body: string): Promise<Call> {
  const tell = (call: Call) => listeners.forEach((l) => l(call));
  const started = performance.now();
  tell({ path, body });
  let done: Call;
  try {
    const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body });
    done = { path, body, reply: await res.text(), status: res.status, ms: performance.now() - started };
  } catch {
    done = { path, body, reply: "", ms: performance.now() - started };
  }
  tell(done);
  return done;
}

export function parse(reply = "") {
  try {
    return JSON.parse(reply);
  } catch {
    return null;
  }
}

async function call<T>(path: Path, fields: object): Promise<T> {
  const { reply, status } = await send(path, toBody(fields));
  if (!status) throw new Error("Can't reach the engine. Check your connection and try again.");
  const data = parse(reply);
  // The contract reports a failure in the reply itself, with status 200.
  if (data?.error) throw new Error(data.error.message);
  if (status !== 200 || !data) throw new Error(`The engine didn't answer (status ${status}). Try again.`);
  return data;
}

export const find = (query: string, role: string) => call<{ results: Found[] }>("/find", { query, role: role || null });
export const inspect = (url: string, query: string) => call<Outline>("/inspect", { url, query });
export const open = (url: string, slice_id: string) => call<Opened>("/open", { url, slice_id });

/** Also starts the engine while the visitor is still typing. */
export async function health(): Promise<Health | null> {
  try {
    const res = await fetch("/health");
    return res.ok ? await res.json() : null;
  } catch {
    return null;
  }
}

/** How long the whole page is, if the engine still has it in memory. */
export async function pageTokens(url: string): Promise<number | null> {
  try {
    const res = await fetch("/size", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) });
    return res.ok ? ((await res.json()).tokens ?? null) : null;
  } catch {
    return null;
  }
}

export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something failed. Try again.");
