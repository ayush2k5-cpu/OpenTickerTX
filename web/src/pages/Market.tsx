import { useEffect, useState } from "react";
import { Link } from "react-router";
import { formatAsOf } from "../format";
import "./market.css";

type IndexCard = {
  symbol: string;
  last_close: number;
  day_change_pct: number | null;
  trend: number[];
};

type Stock = {
  symbol: string;
  day_change_pct: number | null;
  volume: number | null;
  turnover: number | null;
};

type Overview = {
  as_of: string | null;
  indices: IndexCard[];
  gainers: Stock[];
  losers: Stock[];
  most_active_by_volume: Stock[];
  most_active_by_turnover: Stock[];
  breadth: { advances: number; declines: number; unchanged: number };
  highs_lows_52w: { highs: number; lows: number; eligible: number };
};

const number = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
const change = new Intl.NumberFormat("en-IN", {
  style: "percent", signDisplay: "exceptZero", maximumFractionDigits: 2,
});

function DayChange({ value }: { value: number | null }) {
  if (value == null) return <>—</>;
  return <span className={value > 0 ? "stock-up" : value < 0 ? "stock-down" : undefined}>
    {change.format(value / 100)}
  </span>;
}

function Trend({ closes }: { closes: number[] }) {
  const low = Math.min(...closes);
  const range = Math.max(...closes) - low;
  const points = closes.map((value, i) => {
    const x = 1 + 198 * i / Math.max(1, closes.length - 1);
    const y = range ? 31 - 30 * (value - low) / range : 16;
    return `${x},${y}`;
  });
  return (
    <svg viewBox="0 0 200 32" preserveAspectRatio="none" role="img"
      aria-label={`Last ${closes.length} closes, from ${number.format(closes[0])} to ${number.format(closes[closes.length - 1])}`}>
      {closes.length === 1 ? <circle cx="1" cy="16" r="1" fill="currentColor" /> :
        <polyline points={points.join(" ")} fill="none" stroke="currentColor"
          strokeWidth="2" vectorEffect="non-scaling-stroke" />}
    </svg>
  );
}

function Ranking({ title, rows, field, label }: {
  title: string; rows: Stock[]; field: "day_change_pct" | "volume" | "turnover"; label: string;
}) {
  return (
    <section className="stock-card">
      <h2>{title}</h2>
      {rows.length === 0 ? <p className="muted">No entries for this session.</p> :
        <table className="market-table" aria-label={title}>
          <thead><tr><th scope="col">Stock</th><th scope="col">{label}</th></tr></thead>
          <tbody>{rows.map((stock) => {
            const value = stock[field];
            return (
              <tr key={stock.symbol}>
                <th scope="row"><Link to={`/stock/${encodeURIComponent(stock.symbol)}`}>{stock.symbol}</Link></th>
                <td>{field === "day_change_pct" ? <DayChange value={value} /> :
                  value == null ? "—" : number.format(value)}</td>
              </tr>
            );
          })}</tbody>
        </table>}
    </section>
  );
}

export default function Market() {
  const [data, setData] = useState<Overview | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/market/overview", { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error();
        return response.json() as Promise<Overview>;
      })
      .then((overview) => { if (!controller.signal.aborted) setData(overview); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, []);

  return (
    <div className="market-page">
      <header><h1>Market overview</h1>
        {data && <p className="muted">{formatAsOf(data.as_of)}</p>}
      </header>
      {failed && <p role="alert">Market overview is unavailable.</p>}
      {!data && !failed && <p role="status">Loading market overview…</p>}
      {data && <>
        <section>
          <h2>Indices</h2>
          {data.indices.length === 0 && <p className="muted">No index closes available.</p>}
          <div className="index-grid">
            {data.indices.map((index) => (
              <article key={index.symbol} className="stock-card index-card">
                <h3>{index.symbol}</h3>
                <div><strong>{number.format(index.last_close)}</strong>
                  <span aria-label="Day change"><DayChange value={index.day_change_pct} /></span>
                </div>
                <Trend closes={index.trend} />
              </article>
            ))}
          </div>
        </section>
        <div className="market-summary">
          <section className="stock-card">
            <h2>Market breadth</h2>
            <dl className="market-counts">
              <div><dt>Advances</dt><dd className="stock-up">{number.format(data.breadth.advances)}</dd></div>
              <div><dt>Declines</dt><dd className="stock-down">{number.format(data.breadth.declines)}</dd></div>
              <div><dt>Unchanged</dt><dd>{number.format(data.breadth.unchanged)}</dd></div>
            </dl>
          </section>
          <section className="stock-card">
            <h2>52-week highs and lows</h2>
            {data.highs_lows_52w.eligible > 0 ? <dl className="market-counts">
              <div><dt>New highs</dt><dd>{number.format(data.highs_lows_52w.highs)}</dd></div>
              <div><dt>New lows</dt><dd>{number.format(data.highs_lows_52w.lows)}</dd></div>
            </dl> : <p className="muted">Waiting for a year of stock history.</p>}
          </section>
          {/* Reserved for the Otx13 Market Mood Index. */}
          <section className="stock-card mood-slot"><h2>Market mood</h2><p className="muted">Coming soon</p></section>
        </div>
        <div className="market-rankings">
          <Ranking title="Top gainers" rows={data.gainers} field="day_change_pct" label="Day change" />
          <Ranking title="Top losers" rows={data.losers} field="day_change_pct" label="Day change" />
          <Ranking title="Most active by volume" rows={data.most_active_by_volume} field="volume" label="Shares traded" />
          <Ranking title="Most active by turnover" rows={data.most_active_by_turnover} field="turnover" label="Turnover (₹)" />
        </div>
      </>}
    </div>
  );
}
