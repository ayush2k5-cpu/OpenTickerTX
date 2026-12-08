import { useEffect, useId, useState } from "react";
import { Link } from "react-router";
import { formatAsOf } from "../format";
import { countShort, percentChange, plain, rupeeShort } from "../numbers";
import UniverseSettings from "../UniverseSettings";
import CountUp from "../vendor/react-bits/CountUp";
import LogoLoop, { type LogoItem } from "../vendor/react-bits/LogoLoop";
import SplitFlapText from "../vendor/react-bits/SplitFlapText";
import { Change, State, Tile } from "../ui";
import SectorHeatmap from "./SectorHeatmap";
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

type Mood = {
  date: string;
  score: number;
  zone: string;
  components: Record<string, number>;
  missing: string[];
  why: string;
  history: { date: string; score: number }[];
};

const COMPONENT_NAMES: Record<string, string> = {
  breadth: "Breadth",
  highs_lows: "New highs vs lows",
  vix: "India VIX",
  momentum: "Nifty 50 momentum",
  turnover: "Turnover",
};

/** Same bands as opentickertx/mood.py. */
const ZONES = [
  { from: 0, to: 30, name: "Ice cold" },
  { from: 30, to: 50, name: "Chill" },
  { from: 50, to: 70, name: "Heating up" },
  { from: 70, to: 100, name: "On fire" },
];

type Overview = {
  mood: Mood | null;
  as_of: string | null;
  indices: IndexCard[];
  gainers: Stock[];
  losers: Stock[];
  most_active_by_volume: Stock[];
  most_active_by_turnover: Stock[];
  breadth: { advances: number; declines: number; unchanged: number };
  highs_lows_52w: { highs: number; lows: number; eligible: number };
};

function DayChange({ value }: { value: number | null }) {
  return <Change value={value} format={percentChange} />;
}

/** A sparkline with the one fade fill data-viz allows. No axes, one colour. */
function Spark({ values, label, className }: { values: number[]; label: string; className?: string }) {
  const id = useId();
  const low = Math.min(...values);
  const range = Math.max(...values) - low;
  const points = values.map((value, i) => {
    const x = 200 * i / Math.max(1, values.length - 1);
    const y = range ? 30 - 28 * (value - low) / range : 16;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  return (
    <svg viewBox="0 0 200 32" preserveAspectRatio="none" role="img" aria-label={label} className={`spark ${className ?? ""}`}>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="currentColor" stopOpacity="0.28" />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      {values.length > 1 && <>
        <polygon points={`0,32 ${points.join(" ")} 200,32`} fill={`url(#${id})`} />
        <polyline points={points.join(" ")} fill="none" stroke="currentColor" strokeWidth="2"
          vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      </>}
    </svg>
  );
}

/** Index tape: every index on one moving line, like an exchange ticker. Screen readers get a plain list. */
function TickerTape({ indices }: { indices: IndexCard[] }) {
  const items: LogoItem[] = indices.map((index) => ({
    node: (
      <span className="tape-item">
        <span className="tape-name">{index.symbol}</span>
        <span className="tape-value">{plain(index.last_close)}</span>
        <DayChange value={index.day_change_pct} />
      </span>
    ),
  }));
  return (
    <section className="tape" aria-label="Index closes">
      <ul className="sr-only">
        {indices.map((index) => (
          <li key={index.symbol}>{index.symbol} {plain(index.last_close)}, day change {
            index.day_change_pct == null ? "not available" : percentChange(index.day_change_pct)}</li>
        ))}
      </ul>
      <div aria-hidden="true">
        <LogoLoop logos={items} speed={40} gap={48} logoHeight={28} pauseOnHover fadeOut={false} intro={false} ariaLabel="Index closes" />
      </div>
    </section>
  );
}

function ZoneBar({ score }: { score: number }) {
  return (
    <div className="zone-bar">
      <div className="zone-track" aria-hidden="true">
        {ZONES.map((z) => <span key={z.name} style={{ flexGrow: z.to - z.from }} />)}
        <i style={{ left: `${Math.min(100, Math.max(0, score))}%` }} />
      </div>
      <ol className="zone-names">
        {ZONES.map((z) => <li key={z.name} style={{ flexGrow: z.to - z.from }}>{z.name}</li>)}
      </ol>
    </div>
  );
}

/** Mood is the hero: zone in giant tonal type on the deep block, the score on the mid block. */
function MoodTiles({ mood }: { mood: Mood | null }) {
  if (!mood) {
    return (
      <Tile tone="deep" className="hero">
        <h2 className="tile-head">Market mood</h2>
        <p className="mega">Waiting</p>
        <p className="hero-why">Mood shows once enough history is stored.</p>
      </Tile>
    );
  }
  const history = mood.history.map((h) => h.score);
  return <>
    <Tile tone="deep" className="hero">
      <h2 className="tile-head">Market mood</h2>
      <p className="mega">{mood.zone}</p>
      <p className="hero-why">{mood.why}</p>
      {mood.missing.length > 0 && <p className="hero-note">
        Not counted today: {mood.missing.map((k) => COMPONENT_NAMES[k] ?? k).join(", ")}.
      </p>}
    </Tile>
    <Tile tone="mid" className="score">
      <h2 className="tile-head">Mood score</h2>
      <p className="score-number">
        <CountUp to={Math.round(mood.score)} duration={1.2} trigger="load" /><span className="score-of">out of 100</span>
      </p>
      <ZoneBar score={mood.score} />
      {history.length > 1 && <Spark values={history} className="score-spark"
        label={`Mood score over ${history.length} sessions, from ${Math.round(history[0])} to ${Math.round(history[history.length - 1])}`} />}
    </Tile>
  </>;
}

/** The lead index on a departure-board flap display. */
function LeadIndex({ index }: { index: IndexCard }) {
  return (
    <Tile tone="ink" className="lead">
      <h2 className="tile-head">{index.symbol}</h2>
      <SplitFlapText className="lead-flap" text={plain(index.last_close)} charset="0123456789,." loop={false} align="left"
        padTo={plain(index.last_close).length} flipsPerChar={4} stagger={0.05} tileColor="var(--b-deep)" textColor="var(--b-cream)" tileRadius={4} gap={3}
        fontSize="clamp(1.9rem, 5vw, 3.1rem)" />
      <p className="lead-change"><DayChange value={index.day_change_pct} /> today</p>
      {index.trend.length > 1 && <Spark values={index.trend} className="lead-spark"
        label={`Last ${index.trend.length} closes, from ${plain(index.trend[0])} to ${plain(index.trend[index.trend.length - 1])}`} />}
    </Tile>
  );
}

function Ranking({ title, rows, field, label }: {
  title: string; rows: Stock[]; field: "day_change_pct" | "volume" | "turnover"; label: string;
}) {
  return (
    <section className="ranking">
      <h2 className="section-head">{title}</h2>
      {rows.length === 0 ? <State kind="empty">No entries for this session.</State> :
        <table className="data-table market-table">
          <thead><tr><th scope="col">Stock</th><th scope="col">{label}</th></tr></thead>
          <tbody>{rows.map((stock) => {
            const value = stock[field];
            return (
              <tr key={stock.symbol}>
                <th scope="row"><Link to={`/stock/${encodeURIComponent(stock.symbol)}`}>{stock.symbol}</Link></th>
                <td>{field === "day_change_pct" ? <DayChange value={value} /> :
                  value == null ? "—" : field === "turnover" ? rupeeShort(value) : countShort(value)}</td>
              </tr>
            );
          })}</tbody>
        </table>}
    </section>
  );
}

function Breadth({ breadth }: { breadth: Overview["breadth"] }) {
  const total = breadth.advances + breadth.declines + breadth.unchanged;
  const share = (n: number) => `${total ? (100 * n) / total : 0}%`;
  return (
    <Tile tone="well" className="breadth">
      <h2 className="tile-head">Advances and declines</h2>
      <dl className="big-counts">
        <div><dt>advanced</dt><dd className="change change-up">{plain(breadth.advances)}</dd></div>
        <div><dt>declined</dt><dd className="change change-down">{plain(breadth.declines)}</dd></div>
        <div><dt>unchanged</dt><dd>{plain(breadth.unchanged)}</dd></div>
      </dl>
      {total > 0 && <div className="breadth-bar" aria-hidden="true">
        <span className="bar-up" style={{ width: share(breadth.advances) }} />
        <span className="bar-flat" style={{ width: share(breadth.unchanged) }} />
        <span className="bar-down" style={{ width: share(breadth.declines) }} />
      </div>}
    </Tile>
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

  const lead = data?.indices[0];

  return (
    <div className="market-page">
      <header className="page-head">
        <h1>Market overview</h1>
        {data && <p className="muted"><time>{formatAsOf(data.as_of)}</time></p>}
      </header>
      <UniverseSettings prompt />
      {failed && <State kind="error">Market overview is unavailable.</State>}
      {!data && !failed && <State kind="loading">Loading market overview…</State>}
      {data && <>
        {data.indices.length > 0 ? <TickerTape indices={data.indices} /> :
          <State kind="empty">No index closes available.</State>}
        <div className="bento">
          <MoodTiles mood={data.mood} />
          {lead && <LeadIndex index={lead} />}
          <Breadth breadth={data.breadth} />
          <Tile tone="pop" className="highs">
            <h2 className="tile-head">52-week highs and lows</h2>
            {data.highs_lows_52w.eligible > 0 ? <dl className="big-counts">
              <div><dt>new highs</dt><dd>{plain(data.highs_lows_52w.highs)}</dd></div>
              <div><dt>new lows</dt><dd>{plain(data.highs_lows_52w.lows)}</dd></div>
            </dl> : <p>Waiting for a year of stock history.</p>}
          </Tile>
        </div>
        <div className="rankings">
          <Ranking title="Top gainers" rows={data.gainers} field="day_change_pct" label="Day change" />
          <Ranking title="Top losers" rows={data.losers} field="day_change_pct" label="Day change" />
          <Ranking title="Most traded" rows={data.most_active_by_volume} field="volume" label="Shares traded" />
          <Ranking title="Biggest turnover" rows={data.most_active_by_turnover} field="turnover" label="Turnover" />
        </div>
        <SectorHeatmap key={data.as_of} asOf={data.as_of} />
      </>}
    </div>
  );
}
