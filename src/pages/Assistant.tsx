import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button, Notice } from "../components/ui";
import { config } from "../config";
import { api } from "../lib/api";
import { errorText, useTitle } from "../lib/hooks";
import type { Message } from "../lib/types";

export function Assistant() {
  useTitle("Assistant");
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (messages.length) end.current?.scrollIntoView({ block: "end" });
  }, [messages, busy, error]);

  async function ask(history: Message[]) {
    setMessages(history);
    setBusy(true);
    setError(undefined);
    try {
      const { reply } = await api.ask(history);
      setMessages([...history, { role: "assistant", content: reply }]);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  function send(text: string) {
    const content = text.trim();
    if (!content || busy) return;
    setDraft("");
    ask([...messages, { role: "user", content }]);
  }

  return (
    <div className="chat">
      <h1>Assistant</h1>
      <div className="chat-log" role="log" aria-label="Conversation">
        {messages.length === 0 && (
          <div className="stack">
            <p>Ask a question, or start with one of these.</p>
            <div className="row">
              {config.assistantPrompts.map((p) => <Button key={p} variant="white" onClick={() => send(p)}>{p}</Button>)}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`bubble bubble-${m.role} fill-${m.role === "user" ? "yellow" : "white"}`}>
            <span className="sr-only">{m.role === "user" ? "You: " : "Assistant: "}</span>
            {m.content}
          </div>
        ))}
        {busy && <p>Thinking…</p>}
        {error && (
          <Notice color="red">
            <p>{error}</p>
            <Button variant="white" onClick={() => ask(messages)}>Try again</Button>
          </Notice>
        )}
        <div ref={end} />
      </div>
      <form className="chat-form" onSubmit={(e: FormEvent) => { e.preventDefault(); send(draft); }}>
        <input className="input" aria-label="Your question" placeholder="Ask a question" value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" />
        <Button type="submit" busy={busy}>Send</Button>
      </form>
    </div>
  );
}
