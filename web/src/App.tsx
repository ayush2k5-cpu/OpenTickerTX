import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router";
import { formatAsOf, priceActionNotice, refreshNotice, type RefreshStatus } from "./format";
import { PAGES } from "./pages/registry";
import { RefreshContext } from "./refresh";
import StockSearch from "./StockSearch";
import { ThemeToggle, Wordmark } from "./ui";

type Health = { app_version: string; schema_version: number; data_as_of: string | null };

const POLL_MS = 2000;
// The app starts updates by itself, so an idle page still has to look now and then.
const IDLE_POLL_MS = 60_000;

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [refresh, setRefresh] = useState<RefreshStatus | null>(null);
  const [showDataTerms, setShowDataTerms] = useState(false);

  // Poll, quickly while a refresh runs, so progress and the data-as-of badge keep moving.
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
    const timer = setInterval(load, running ? POLL_MS : IDLE_POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [running]);

  const notices = { refresh: refreshNotice(refresh), priceActions: priceActionNotice(refresh) };
  const marketRevision = [health?.data_as_of, refresh?.last_success, refresh?.last_error].join("|");

  return (
    <div className="shell">
      <header className="topbar">
        <NavLink to="/" className="brand-link" aria-label="OpenTickerTX home"><Wordmark /></NavLink>
        <StockSearch />
        <nav className="nav">
          {PAGES.filter((p) => p.navLabel).map((p) => (
            <NavLink key={p.path} to={p.path} end>
              {p.navLabel}
            </NavLink>
          ))}
        </nav>
        <div className="topbar-meta">
          <span className="badge">{health ? formatAsOf(health.data_as_of) : "Connecting..."}</span>
          <ThemeToggle />
        </div>
      </header>
      {Object.entries(notices).map(([key, notice]) => notice && (
        <div key={key} className={`notice notice-${notice.tone}`} role="status">
          {notice.text}
        </div>
      ))}
      <main className="content">
        <RefreshContext.Provider value={{ status: refresh, report: setRefresh }}>
          <Routes>
            {PAGES.map(({ path, component: Page }) => (
              <Route key={path} path={path} element={<Page key={path === "/" ? marketRevision : path} />} />
            ))}
          </Routes>
        </RefreshContext.Provider>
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
