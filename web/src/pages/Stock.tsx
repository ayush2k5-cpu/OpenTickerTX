import { useEffect, useState } from "react";
import { useParams } from "react-router";
import { addToWatchlist, loadWatchlist, removeFromWatchlist } from "../watchlist";
import StockChart, { type Bar } from "./StockChart";

const RANGES = ["1W", "1M", "6M", "1Y", "5Y"] as const;
type Range = (typeof RANGES)[number];
type StockBars = { symbol: string; name: string | null; bars: Bar[] };

const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const changeAmount = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  signDisplay: "exceptZero",
});
const changePercent = new Intl.NumberFormat("en-IN", {
  style: "percent",
  maximumFractionDigits: 2,
  signDisplay: "exceptZero",
});

function WatchlistToggle({ symbol }: { symbol: string }) {
  const [watched, setWatched] = useState<boolean | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    loadWatchlist(controller.signal)
      .then((rows) => {
        if (!controller.signal.aborted) setWatched(rows.some((row) => row.symbol === symbol));
      })
      .catch(() => { if (!controller.signal.aborted) setError("Watchlist is unavailable."); });
    return () => controller.abort();
  }, [symbol]);

  async function toggle() {
    setSaving(true);
    setError(null);
    try {
      await (watched ? removeFromWatchlist(symbol) : addToWatchlist(symbol));
      setWatched(!watched);
    } catch {
      setError("Could not update the watchlist.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="stock-watchlist">
      <button className="watchlist-button" type="button" disabled={watched == null || saving} onClick={toggle}>
        {watched == null ? "Watchlist" : watched ? "Remove from watchlist" : "Add to watchlist"}
      </button>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}

function StockDetails({ symbol }: { symbol: string }) {
  const [range, setRange] = useState<Range>("1Y");
  const [candles, setCandles] = useState(false);
  const [stock, setStock] = useState<StockBars | null>(null);
  const [pending, setPending] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    async function loadBars() {
      try {
        const response = await fetch(`/api/stocks/${encodeURIComponent(symbol)}/bars?range=${range}`, {
          signal: controller.signal,
        });
        if (response.status === 404) {
          if (!controller.signal.aborted) setError("Stock not found.");
          return;
        }
        if (!response.ok) throw new Error("Stock bars request failed");
        const data: StockBars = await response.json();
        if (!controller.signal.aborted) setStock(data);
      } catch {
        if (!controller.signal.aborted) setError("Stock prices are unavailable.");
      } finally {
        if (!controller.signal.aborted) setPending(false);
      }
    }

    void loadBars();
    return () => controller.abort();
  }, [range, symbol]);

  const latest = stock?.bars.at(-1);
  const close = latest?.close;
  const previous = latest?.prev_close;
  const change = close != null && previous != null ? close - previous : null;
  const percent = change != null && previous ? change / previous : null;

  function selectRange(option: Range) {
    if (range === option) return;
    setPending(true);
    setError(null);
    setRange(option);
  }

  return (
    <section className="stock-page">
      <header className="stock-heading">
        <h1>{stock?.name || stock?.symbol || symbol}</h1>
        {stock?.name && stock.name !== stock.symbol && <span className="muted">{stock.symbol}</span>}
        {stock && <WatchlistToggle symbol={stock.symbol} />}
        {stock && (
          <dl className="stock-prices">
            <div>
              <dt>Last close</dt>
              <dd>{close == null ? "—" : currency.format(close)}</dd>
            </div>
            <div>
              <dt>Day change</dt>
              <dd className={change ? (change > 0 ? "stock-up" : "stock-down") : undefined}>
                {change == null ? "—" : changeAmount.format(change)}
                {percent != null && ` (${changePercent.format(percent)})`}
              </dd>
            </div>
          </dl>
        )}
      </header>
      {(stock || pending) && (
        <div className="stock-chart-panel">
          <div className="stock-chart-controls">
            <div role="group" aria-label="Chart range">
              {RANGES.map((option) => (
                <button
                  key={option}
                  type="button"
                  aria-pressed={range === option}
                  onClick={() => selectRange(option)}
                >
                  {option}
                </button>
              ))}
            </div>
            <div role="group" aria-label="Chart type">
              <button type="button" aria-pressed={!candles} onClick={() => setCandles(false)}>
                Line
              </button>
              <button type="button" aria-pressed={candles} onClick={() => setCandles(true)}>
                Candles
              </button>
            </div>
          </div>
          <div className="stock-chart-body" aria-busy={pending}>
            {pending && <p role="status">Loading prices…</p>}
            {!pending && !error && stock && (stock.bars.length ? (
              <StockChart bars={stock.bars} candles={candles} />
            ) : (
              <p>No prices stored yet.</p>
            ))}
            {error && <p role="alert">{error}</p>}
          </div>
        </div>
      )}
      {error && !stock && <p role="alert">{error}</p>}
    </section>
  );
}

export default function Stock() {
  const { symbol = "" } = useParams();
  return <StockDetails key={symbol} symbol={symbol} />;
}
