export type User = { id: string; name: string; email: string };
export type Session = { user: User; token: string };

export const STATUSES = ["ready", "active", "done"] as const;
export type Status = (typeof STATUSES)[number];
export const STATUS_LABEL: Record<Status, string> = {
  ready: "Ready",
  active: "Cooking",
  done: "Done",
};

export type Item = {
  id: string;
  name: string;
  description: string;
  category: string;
  status: Status;
  updatedAt: string; // ISO 8601
};
export type ItemInput = Pick<Item, "name" | "description" | "category" | "status">;

export type Dashboard = {
  stats: { label: string; value: number }[];
  week: { day: string; count: number }[];
  recent: Item[];
};

export type Message = { role: "user" | "assistant"; content: string };
