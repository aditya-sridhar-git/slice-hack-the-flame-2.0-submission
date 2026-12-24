import { Link } from "react-router";
import { useTitle } from "../lib/hooks";

export function NotFound() {
  useTitle("Page not found");
  return (
    <main className="auth fill-red">
      <div className="card fill-white auth-card stack">
        <h1>Page not found</h1>
        <p>The link may be wrong, or the page may have moved.</p>
        <Link to="/" className="button button-black">Go to the home page</Link>
      </div>
    </main>
  );
}
