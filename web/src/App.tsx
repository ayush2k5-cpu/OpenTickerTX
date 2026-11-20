import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router";
import { formatAsOf, refreshNotice, type RefreshStatus } from "./format";
import { PAGES } from "./pages/registry";

type Health = { app_version: string; schema_version: number; data_as_of: string | null };

const POLL_MS = 2000;

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [refresh, setRefresh] = useState<RefreshStatus | null>(null);

  // Poll while a refresh runs so progress and the data-as-of badge keep moving.
  const running = refresh?.state === "running";
  useEffect(() => {
    let cancelled = false;
    const load = () => {
      fetch("/api/health")
        .then((r) => r.json())
        .then((h) => !cancelled && setHealth(h))
        .catch(() => !cancelled && setHealth(null));
      fetch("/api/refresh/status")
        .then((r) => r.json())
        .then((s) => !cancelled && setRefresh(s))
        .catch(() => undefined);
    };
    load();
    if (!running) return () => void (cancelled = true);
    const timer = setInterval(load, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [running]);

  const notice = refreshNotice(refresh);

  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand">OpenTickerTX</span>
        <input className="search" type="search" placeholder="Search stocks (coming soon)" disabled />
        <nav className="nav">
          {PAGES.filter((p) => p.navLabel).map((p) => (
            <NavLink key={p.path} to={p.path} end>
              {p.navLabel}
            </NavLink>
          ))}
        </nav>
        <span className="badge">{health ? formatAsOf(health.data_as_of) : "Connecting..."}</span>
      </header>
      {notice && (
        <div className={`notice notice-${notice.tone}`} role="status">
          {notice.text}
        </div>
      )}
      <main className="content">
        <Routes>
          {PAGES.map(({ path, component: Page }) => (
            <Route key={path} path={path} element={<Page />} />
          ))}
        </Routes>
      </main>
      <footer className="footer">Not investment advice. Not SEBI registered.</footer>
    </div>
  );
}
