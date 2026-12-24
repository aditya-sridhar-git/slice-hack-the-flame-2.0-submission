import type { Dashboard, Item, ItemInput, Message, Session, User } from "./types";

/** Sample backend. Items live in localStorage so edits survive a refresh. */
const KEY = "sample-items";
const HOUR = 3_600_000;
const ago = (hours: number) => new Date(Date.now() - hours * HOUR).toISOString();

const seed = (): Item[] => [
  { id: "1", name: "Masala dosa", category: "Breakfast", status: "active", updatedAt: ago(1), description: "Ferment the batter overnight. Keep the pan hot and the potato filling dry." },
  { id: "2", name: "Tomato rasam", category: "Lunch", status: "ready", updatedAt: ago(4), description: "Crush the pepper and cumin fresh. Take it off the heat as soon as it froths." },
  { id: "3", name: "Paneer tikka", category: "Dinner", status: "active", updatedAt: ago(7), description: "Marinate for two hours. Char on high heat and finish with lime." },
  { id: "4", name: "Lemon rice", category: "Lunch", status: "done", updatedAt: ago(26), description: "Use cooled rice so the grains stay separate." },
  { id: "5", name: "Banana chips", category: "Snack", status: "done", updatedAt: ago(49), description: "Slice straight into the oil and salt while hot." },
  { id: "6", name: "Dal tadka", category: "Dinner", status: "ready", updatedAt: ago(73), description: "Temper the garlic last and pour it over at the table." },
];

/** Add ?mock=slow, ?mock=error or ?mock=empty to a URL to preview those states. */
const mode = () => new URLSearchParams(location.search).get("mock");

async function reply<T>(make: () => T): Promise<T> {
  await new Promise((r) => setTimeout(r, mode() === "slow" ? 4000 : 350));
  if (mode() === "error") throw new Error("Can't reach the server. Check your connection and try again.");
  return make();
}

function read(): Item[] {
  if (mode() === "empty") return [];
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (Array.isArray(saved)) return saved;
  } catch {
    // Unreadable data: fall through and start again from the samples.
  }
  const items = seed();
  write(items);
  return items;
}
const write = (items: Item[]) => localStorage.setItem(KEY, JSON.stringify(items));

const newest = (items: Item[]) =>
  [...items].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));

function find(id: string) {
  const item = read().find((i) => i.id === id);
  if (!item) throw new Error("That one doesn't exist. It may have been deleted.");
  return item;
}

const session = (name: string, email: string): Session => ({
  user: { id: "demo", name, email },
  token: "sample-token",
});

export const mock = {
  login: (body: { email: string; password: string }) =>
    reply(() => session(body.email.split("@")[0], body.email)),

  signup: (body: { name: string; email: string; password: string }) =>
    reply(() => session(body.name, body.email)),

  updateMe: (body: Pick<User, "name" | "email">) =>
    reply((): User => ({ id: "demo", ...body })),

  dashboard: () =>
    reply((): Dashboard => {
      const items = read();
      const count = (s: Item["status"]) => items.filter((i) => i.status === s).length;
      return {
        stats: [
          { label: "Total", value: items.length },
          { label: "Cooking", value: count("active") },
          { label: "Ready", value: count("ready") },
          { label: "Done", value: count("done") },
        ],
        week: items.length
          ? [4, 7, 5, 9, 6, 12, 8].map((n, i) => ({
              day: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i],
              count: n,
            }))
          : [],
        recent: newest(items).slice(0, 4),
      };
    }),

  listItems: () => reply(() => newest(read())),
  getItem: (id: string) => reply(() => find(id)),

  createItem: (body: ItemInput) =>
    reply(() => {
      const item: Item = { ...body, id: crypto.randomUUID(), updatedAt: new Date().toISOString() };
      write([item, ...read()]);
      return item;
    }),

  updateItem: (id: string, body: ItemInput) =>
    reply(() => {
      const item: Item = { ...find(id), ...body, updatedAt: new Date().toISOString() };
      write(read().map((i) => (i.id === id ? item : i)));
      return item;
    }),

  deleteItem: (id: string) =>
    reply((): void => {
      write(read().filter((i) => i.id !== id));
    }),

  ask: (messages: Message[]) =>
    reply(() => ({
      reply: `This is a sample reply to "${messages.at(-1)?.content ?? ""}". Connect the backend to get real answers.`,
    })),
};
