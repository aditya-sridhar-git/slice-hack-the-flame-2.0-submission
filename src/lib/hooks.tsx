import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { config } from "../config";
import { loadSession, saveSession } from "./api";
import type { Session } from "./types";

export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something failed. Try again.");

/** Load data on mount and whenever `key` changes. Results for an old key are ignored. */
export function useLoad<T>(load: () => Promise<T>, key = "") {
  const [state, setState] = useState<{ data?: T; error?: string }>({});
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let current = true;
    setState({});
    load().then(
      (data) => current && setState({ data }),
      (e) => current && setState({ error: errorText(e) }),
    );
    return () => {
      current = false;
    };
    // `load` is a new function each render; `key` says when it really changed.
  }, [key, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  const setData = useCallback((data: T) => setState({ data }), []);
  return { ...state, retry, setData };
}

export function useTitle(title?: string) {
  useEffect(() => {
    document.title = title ? `${title} | ${config.name}` : config.name;
  }, [title]);
}

type Auth = { session: Session | null; setSession: (s: Session | null) => void };
const AuthContext = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setState] = useState(loadSession);
  const setSession = useCallback((s: Session | null) => {
    saveSession(s);
    setState(s);
  }, []);

  useEffect(() => {
    const expire = () => setSession(null);
    window.addEventListener("session-expired", expire);
    return () => window.removeEventListener("session-expired", expire);
  }, [setSession]);

  return <AuthContext value={{ session, setSession }}>{children}</AuthContext>;
}

export function useAuth() {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth needs AuthProvider");
  return auth;
}
