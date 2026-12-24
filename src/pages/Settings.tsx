import { useState, type FormEvent } from "react";
import { Button, Card, Field, Notice, useToast } from "../components/ui";
import { api } from "../lib/api";
import { errorText, useAuth, useTitle } from "../lib/hooks";

export function Settings() {
  useTitle("Settings");
  const { session, setSession } = useAuth();
  const toast = useToast();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  if (!session) return null;

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy || !session) return;
    const form = new FormData(e.currentTarget);
    const name = String(form.get("name")).trim();
    const email = String(form.get("email")).trim();
    const found: Record<string, string> = {};
    if (!name) found.name = "Enter your name.";
    if (!/^\S+@\S+\.\S+$/.test(email)) found.email = "Enter an email like name@example.com.";
    setErrors(found);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      setSession({ ...session, user: await api.updateMe({ name, email }) });
      toast("Changes saved");
    } catch (err) {
      setErrors({ form: errorText(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Settings</h1>
      <Card className="narrow">
        <form className="stack" onSubmit={submit} noValidate>
          <h2>Profile</h2>
          {errors.form && <Notice color="red">{errors.form}</Notice>}
          <Field label="Name" error={errors.name}>
            {(p) => <input {...p} name="name" defaultValue={session.user.name} autoComplete="name" />}
          </Field>
          <Field label="Email" error={errors.email}>
            {(p) => <input {...p} name="email" type="email" defaultValue={session.user.email} autoComplete="email" />}
          </Field>
          <Button type="submit" busy={busy}>Save changes</Button>
        </form>
      </Card>
      <div><Button variant="white" onClick={() => setSession(null)}>Log out</Button></div>
    </>
  );
}
