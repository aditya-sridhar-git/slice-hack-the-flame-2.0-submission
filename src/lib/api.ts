import { mock } from "./mock";
import type { Dashboard, Item, ItemInput, Message, Session, User } from "./types";

/**
 * The only file that talks to the backend.
 * With VITE_API_URL set, calls go over HTTP. Without it, they use sample data.
 */
const BASE = import.meta.env.VITE_API_URL?.replace(/\/$/, "");
export const usingSampleData = !BASE;

const SESSION_KEY = "session";

export function loadSession(): Session | null {
  try {
    return JSON.parse(localStorage.getItem(SESSION_KEY) ?? "null");
  } catch {
    return null;
  }
}
export function saveSession(session: Session | null) {
  if (session) localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  else localStorage.removeItem(SESSION_KEY);
}

async function http<T>(method: string, path: string, body?: unknown): Promise<T> {
  const token = loadSession()?.token;
  let res: Response;
  try {
    res = await fetch(BASE + path, {
      method,
      headers: {
        ...(body !== undefined && { "Content-Type": "application/json" }),
        ...(token && { Authorization: `Bearer ${token}` }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  if (res.status === 401 && token) window.dispatchEvent(new Event("session-expired"));
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new Error(data?.message ?? `The server returned an error (${res.status}).`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

const id = encodeURIComponent;

const real: typeof mock = {
  login: (body: { email: string; password: string }) => http<Session>("POST", "/auth/login", body),
  signup: (body: { name: string; email: string; password: string }) =>
    http<Session>("POST", "/auth/signup", body),
  updateMe: (body: Pick<User, "name" | "email">) => http<User>("PATCH", "/me", body),
  dashboard: () => http<Dashboard>("GET", "/dashboard"),
  listItems: () => http<Item[]>("GET", "/items"),
  getItem: (itemId: string) => http<Item>("GET", `/items/${id(itemId)}`),
  createItem: (body: ItemInput) => http<Item>("POST", "/items", body),
  updateItem: (itemId: string, body: ItemInput) => http<Item>("PATCH", `/items/${id(itemId)}`, body),
  deleteItem: (itemId: string) => http<void>("DELETE", `/items/${id(itemId)}`),
  ask: (messages: Message[]) => http<{ reply: string }>("POST", "/assistant", { messages }),
};

export const api = BASE ? real : mock;
