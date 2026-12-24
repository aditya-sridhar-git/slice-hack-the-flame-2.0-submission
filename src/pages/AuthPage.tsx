import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation } from "react-router";
import { Button, Card, Field, Notice } from "../components/ui";
import { config } from "../config";
import { api, usingSampleData } from "../lib/api";
import { errorText, useAuth, useTitle } from "../lib/hooks";

export function AuthPage({ mode }: { mode: "login" | "signup" }) {
  const signup = mode === "signup";
  const title = signup ? "Create an account" : "Log in";
  useTitle(title);
  const { session, setSession } = useAuth();
  const location = useLocation();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  // Also handles the redirect after a successful login.
  if (session) return <Navigate to={location.state?.from ?? "/app"} replace />;

  async function run(action: () => ReturnType<typeof api.login>) {
    setBusy(true);
    try {
      setSession(await action());
    } catch (err) {
      setErrors({ form: errorText(err) });
      setBusy(false);
    }
  }

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = new FormData(e.currentTarget);
    const name = String(form.get("name") ?? "").trim();
    const email = String(form.get("email")).trim();
    const password = String(form.get("password"));
    const found: Record<string, string> = {};
    if (signup && !name) found.name = "Enter your name.";
    if (!/^\S+@\S+\.\S+$/.test(email)) found.email = "Enter an email like name@example.com.";
    if (!password) found.password = "Enter your password.";
    else if (signup && password.length < 8) found.password = "Use at least 8 characters.";
    setErrors(found);
    if (Object.keys(found).length) return;
    run(() => (signup ? api.signup({ name, email, password }) : api.login({ email, password })));
  }

  return (
    <main className={`auth fill-${signup ? "green" : "blue"}`}>
      <Card className="auth-card stack">
        <Link to="/" className="logo">{config.name}</Link>
        <h1>{title}</h1>
        {errors.form && <Notice color="red">{errors.form}</Notice>}
        <form className="stack" onSubmit={submit} noValidate>
          {signup && (
            <Field label="Name" error={errors.name}>
              {(p) => <input {...p} name="name" autoComplete="name" />}
            </Field>
          )}
          <Field label="Email" error={errors.email}>
            {(p) => <input {...p} name="email" type="email" autoComplete="email" />}
          </Field>
          <Field label="Password" error={errors.password} hint={signup ? "At least 8 characters." : undefined}>
            {(p) => <input {...p} name="password" type="password" autoComplete={signup ? "new-password" : "current-password"} />}
          </Field>
          <Button type="submit" busy={busy}>{busy ? "One moment" : title}</Button>
        </form>
        {usingSampleData && (
          <Button variant="yellow" busy={busy} onClick={() => run(() => api.login({ email: "demo@example.com", password: "demo" }))}>
            Use the demo account
          </Button>
        )}
        <p>
          {signup ? "Already have an account? " : "New here? "}
          <Link to={signup ? "/login" : "/signup"} state={location.state} className="text-link">
            {signup ? "Log in" : "Create an account"}
          </Link>
        </p>
      </Card>
    </main>
  );
}
