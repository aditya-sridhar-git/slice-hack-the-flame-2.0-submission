import { Link, Navigate, NavLink, Outlet, useLocation } from "react-router";
import { config } from "../config";
import { usingSampleData } from "../lib/api";
import { useAuth } from "../lib/hooks";

/** Signed-in shell: sidebar on wide screens, bottom bar on phones. */
export function AppLayout() {
  const { session } = useAuth();
  const { pathname } = useLocation();
  if (!session) return <Navigate to="/login" replace state={{ from: pathname }} />;

  return (
    <div className="shell">
      <a href="#main" className="skip">Skip to content</a>
      <header className="shell-side">
        <Link to="/" className="logo">{config.name}</Link>
        <nav className="shell-nav" aria-label="Main">
          {config.nav.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/app"}>{n.label}</NavLink>
          ))}
        </nav>
        {usingSampleData && <p className="shell-note">Showing sample data</p>}
      </header>
      <main id="main" className="shell-main" tabIndex={-1}><Outlet /></main>
    </div>
  );
}
