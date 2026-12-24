import { useState, type FormEvent } from "react";
import { capitalize, config } from "../config";
import { errorText } from "../lib/hooks";
import { STATUSES, STATUS_LABEL, type Item, type ItemInput, type Status } from "../lib/types";
import { Button, Field, Notice } from "./ui";

type Props = { item?: Item; onSave: (input: ItemInput) => Promise<void>; onCancel: () => void };

export function ItemForm({ item, onSave, onCancel }: Props) {
  const [nameError, setNameError] = useState<string>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = new FormData(e.currentTarget);
    const name = String(form.get("name")).trim();
    setError(undefined);
    setNameError(name ? undefined : `Enter a name for this ${config.item.one}.`);
    if (!name) return;
    setBusy(true);
    try {
      await onSave({
        name,
        description: String(form.get("description")).trim(),
        category: String(form.get("category")),
        status: form.get("status") as Status,
      });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={submit} noValidate>
      {error && <Notice color="red">{error}</Notice>}
      <Field label="Name" error={nameError}>
        {(p) => <input {...p} name="name" defaultValue={item?.name} autoComplete="off" maxLength={80} />}
      </Field>
      <div className="form-pair">
        <Field label="Category">
          {(p) => (
            <select {...p} name="category" defaultValue={item?.category}>
              {config.categories.map((c) => <option key={c}>{c}</option>)}
            </select>
          )}
        </Field>
        <Field label="Status">
          {(p) => (
            <select {...p} name="status" defaultValue={item?.status}>
              {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
            </select>
          )}
        </Field>
      </div>
      <Field label="Notes">
        {(p) => <textarea {...p} name="description" rows={4} defaultValue={item?.description} />}
      </Field>
      <div className="row">
        <Button type="submit" busy={busy}>{item ? "Save changes" : `Add ${config.item.one}`}</Button>
        <Button variant="white" onClick={onCancel}>Cancel</Button>
      </div>
      <span className="sr-only" role="status">{busy ? `Saving ${capitalize(config.item.one)}` : ""}</span>
    </form>
  );
}
