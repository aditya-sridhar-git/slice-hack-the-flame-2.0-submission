import { useState } from "react";
import { Link } from "react-router";
import { BarChart } from "../components/BarChart";
import { Button, Card, EmptyState, ErrorState, Field, Loading, Modal, Notice, StatusTag, useToast, type Color } from "../components/ui";
import { config } from "../config";
import { useTitle } from "../lib/hooks";
import { STATUSES } from "../lib/types";

const COLORS: Color[] = ["yellow", "red", "blue", "green", "orange", "white"];

/** Every building block on one page, for copying into new screens. */
export function Components() {
  useTitle("Components");
  const [open, setOpen] = useState(false);
  const toast = useToast();
  return (
    <>
      <header className="topbar"><Link to="/" className="logo">{config.name}</Link></header>
      <main className="section stack-lg">
        <h1>Components</h1>

        <section className="stack">
          <h2>Buttons</h2>
          <div className="row">
            <Button>Black</Button>
            <Button variant="yellow">Yellow</Button>
            <Button variant="red">Red</Button>
            <Button variant="white">White</Button>
            <Button busy>Busy</Button>
          </div>
        </section>

        <section className="stack">
          <h2>Cards</h2>
          <div className="swatches">{COLORS.map((c) => <Card key={c} color={c}><h3>{c}</h3><p>Black text on a flat fill.</p></Card>)}</div>
        </section>

        <section className="stack">
          <h2>Tags and highlight</h2>
          <div className="row"><span className="tag">Tag</span>{STATUSES.map((s) => <StatusTag key={s} status={s} />)}</div>
          <p>Use a <mark className="highlight">highlight</mark> inside a sentence.</p>
        </section>

        <section className="stack narrow">
          <h2>Form fields</h2>
          <Field label="Text" hint="A hint goes here.">{(p) => <input {...p} />}</Field>
          <Field label="With an error" error="Say what's wrong and how to fix it.">{(p) => <input {...p} defaultValue="Oops" />}</Field>
          <Field label="Select">{(p) => <select {...p}><option>One</option><option>Two</option></select>}</Field>
          <Field label="Long text">{(p) => <textarea {...p} rows={3} />}</Field>
        </section>

        <section className="stack">
          <h2>Dialog, toast and notices</h2>
          <div className="row">
            <Button variant="white" onClick={() => setOpen(true)}>Open dialog</Button>
            <Button variant="white" onClick={() => toast("Changes saved")}>Show toast</Button>
          </div>
          <Notice>Something worth knowing.</Notice>
          <Notice color="red">Something went wrong.</Notice>
          <Modal open={open} title="A dialog" onClose={() => setOpen(false)}>
            <p>Press Escape or click outside to close it.</p>
          </Modal>
        </section>

        <section className="stack narrow">
          <h2>Chart</h2>
          <Card><BarChart title="Sample chart" unit="things" data={[{ label: "A", value: 3 }, { label: "B", value: 8 }, { label: "C", value: 5 }]} /></Card>
        </section>

        <section className="stack">
          <h2>Loading, empty and error</h2>
          <Loading rows={2} />
          <EmptyState title="Nothing here yet" text="Tell people how to add the first one." />
          <ErrorState message="Say what happened." onRetry={() => toast("Retried")} />
        </section>
      </main>
    </>
  );
}
