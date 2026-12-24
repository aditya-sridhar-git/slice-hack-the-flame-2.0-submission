import { Link } from "react-router";
import { Flame } from "../components/Flame";
import { Card, type Color } from "../components/ui";
import { config } from "../config";
import { useAuth, useTitle } from "../lib/hooks";

const STEP_COLORS: Color[] = ["red", "blue", "green"];

export function Landing() {
  useTitle();
  const { session } = useAuth();
  const start = session ? "/app" : "/signup";
  const startLabel = session ? "Open dashboard" : "Create an account";
  return (
    <>
      <header className="topbar">
        <Link to="/" className="logo">{config.name}</Link>
        <nav className="row" aria-label="Main">
          <a href="#how" className="text-link wide-only">How it works</a>
          {!session && <Link to="/login" className="text-link">Log in</Link>}
        </nav>
      </header>
      <main>
        <section className="hero fill-yellow">
          <div className="hero-inner">
            <div className="hero-copy">
              <h1>{config.headline}</h1>
              <p>{config.pitch}</p>
              <Link to={start} className="button button-black">{startLabel}</Link>
            </div>
            <Flame />
          </div>
        </section>

        <section id="how" className="section">
          <h2>How it works</h2>
          <ol className="steps">
            {config.steps.map((s, i) => (
              <li key={s.title} className={`card fill-${STEP_COLORS[i % STEP_COLORS.length]}`}>
                <span className="step-number" aria-hidden="true">{i + 1}</span>
                <h3>{s.title}</h3>
                <p>{s.text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="section">
          <h2>What you get</h2>
          <dl className="features">
            {config.features.map((f) => (
              <div key={f.title}><dt>{f.title}</dt><dd>{f.text}</dd></div>
            ))}
          </dl>
        </section>

        <section className="section">
          <Card color="orange" className="closing">
            <h2>Add your first {config.item.one}</h2>
            <Link to={start} className="button button-white">{startLabel}</Link>
          </Card>
        </section>
      </main>
      <footer className="footer">
        <span>{config.name}</span>
        <Link to="/components" className="text-link">Component library</Link>
      </footer>
    </>
  );
}
