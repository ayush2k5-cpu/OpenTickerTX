import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router";
import { formatAsOf } from "./format";
import { PAGES } from "./pages/registry";

type Health = { app_version: string; schema_version: number; data_as_of: string | null };

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [showDataTerms, setShowDataTerms] = useState(false);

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
          {PAGES.filter((p) => p.navLabel).map((p) => (
            <NavLink key={p.path} to={p.path} end>
              {p.navLabel}
            </NavLink>
          ))}
        </nav>
        <span className="badge">{health ? formatAsOf(health.data_as_of) : "Connecting..."}</span>
      </header>
      <main className="content">
        <Routes>
          {PAGES.map(({ path, component: Page }) => (
            <Route key={path} path={path} element={<Page />} />
          ))}
        </Routes>
      </main>
      <footer className="footer">
        <div>Not investment advice. Not SEBI registered. OpenTickerTX provides market signals only, never buy or sell recommendations.</div>
        <div className="footer-links">
          <button type="button" className="footer-link-btn" onClick={() => setShowDataTerms((prev) => !prev)}>
            {showDataTerms ? "Hide data terms" : "About data"}
          </button>
        </div>
        {showDataTerms && (
          <div className="data-terms-note">
            NSE market data is fetched directly by your local machine for personal, informational, non-commercial use only.
            Data cannot be redistributed, commercially exploited, or used to train or fine-tune AI models.
            Refer to official NSE Terms of Use and NSE MCP terms for details.
          </div>
        )}
      </footer>
    </div>
  );
}
