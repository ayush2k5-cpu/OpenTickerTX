import { useEffect, useState } from "react";
import { formatAsOf } from "./format";

const PAGES = ["Market", "Screener", "Watchlist"] as const;
type Page = (typeof PAGES)[number];

type Health = { app_version: string; schema_version: number; data_as_of: string | null };

export default function App() {
  const [page, setPage] = useState<Page>("Market");
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    fetch("/api/health")
      .then((r) => r.json())
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand">OpenTickerTX</span>
        <input className="search" type="search" placeholder="Search stocks (coming soon)" disabled />
        <nav className="nav">
          {PAGES.map((p) => (
            <button key={p} className={p === page ? "active" : ""} onClick={() => setPage(p)}>
              {p}
            </button>
          ))}
        </nav>
        <span className="badge">{health ? formatAsOf(health.data_as_of) : "Connecting..."}</span>
      </header>
      <main className="content">
        <h1>{page}</h1>
        <p className="muted">This page is not built yet.</p>
      </main>
      <footer className="footer">Not investment advice. Not SEBI registered.</footer>
    </div>
  );
}
