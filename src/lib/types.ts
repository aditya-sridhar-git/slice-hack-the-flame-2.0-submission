/** Replies of the agent-search/1 contract. */
export type Found = { url: string; title: string; date: string | null; trust: number; why: string };
export type Part = { slice_id: string; kind: string; title: string; tokens: number };
export type Warning = { code: string; detail: string };
export type Outline = { outline: Part[]; warnings: Warning[] };
export type Opened = { slice_id: string; kind: string; content: string; date: string | null; warnings: Warning[] };

/** The three calls an agent makes. */
export type Path = "/find" | "/inspect" | "/open";
/** One call as it went over the network. Without `reply`, it is still on its way. */
export type Call = { path: Path; body: string; reply?: string; status?: number; ms?: number };

export type Health = { ok: boolean; search: boolean; gemini_keys: number };
