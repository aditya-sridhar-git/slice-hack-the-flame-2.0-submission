import type { Found, Opened, Outline } from "./types";

/** The only file that talks to the engine. In development, Vite passes these calls on to port 8787. */
async function call<T>(path: string, body: object): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ contract: "agent-search/1", ...body }),
    });
  } catch {
    throw new Error("Can't reach the engine. Check your connection and try again.");
  }
  const data = await res.json().catch(() => null);
  // The contract reports a failure in the reply itself, with status 200.
  if (data?.error) throw new Error(data.error.message);
  if (!res.ok || !data) throw new Error(`The engine didn't answer (status ${res.status}). Try again.`);
  return data;
}

export const find = (query: string, role: string) => call<{ results: Found[] }>("/find", { query, role: role || null });
export const inspect = (url: string, query: string) => call<Outline>("/inspect", { url, query });
export const open = (url: string, slice_id: string) => call<Opened>("/open", { url, slice_id });
/** Starts the engine while the visitor is still typing. */
export const wake = () => void fetch("/health").catch(() => {});

export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something failed. Try again.");
