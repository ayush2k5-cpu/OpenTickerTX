import { useEffect, useState } from "react";
import { useParams } from "react-router";
import { countShort, percent, percentChange, plain, rupee, rupeeChange, rupeeShort } from "../numbers";
import { QuoteLabel, type DisplayPrice } from "../QuoteLabel";
import SplitFlapText from "../vendor/react-bits/SplitFlapText";
import { Change, State, Tile } from "../ui";
import { addToWatchlist, loadWatchlist, removeFromWatchlist } from "../watchlist";
import { currencyNote, formatMultiple, freshness, fundamentalsGroups, type Fundamentals } from "../fundamentals";
import {
  failedChecks,
  healthLine,
  peerLine,
  PILLAR_LABELS,
  pillarWhy,
  scoreWord,
  type RedFlags,
  type Scorecard,
} from "../scorecard";
import { CHART_RANGES, rangeDisabledReason, sliceBars, type ChartRange } from "../chartRange";
import StockChart, { type Bar } from "./StockChart";
import StockBeta, { type Beta } from "./StockBeta";
import StockComparison from "./StockComparison";
import StockNews from "./StockNews";
import StockPeers from "./StockPeers";
import StockSip from "./StockSip";
import StockStatements from "./StockStatements";

const ACTION_LABELS = { split: "Split", bonus: "Bonus", dividend: "Dividend", other: "Other" };
type CorporateAction = { ex_date: string; kind: keyof typeof ACTION_LABELS; purpose: string };
type StockBars = {
  symbol: string;
  name: string | null;
  bars: Bar[];
  corporate_actions: CorporateAction[];
};

const exDate = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "UTC" });

type ForecastSeries = {
  financial_currency: string | null;
  past: { period_end: string; value: number }[];
  projected: { year: number; value: number }[];
  r_squared: number;
  yearly_growth: number;
};

const FORECAST_REASONS = {
  too_few_years: "Not enough history: it needs at least four years.",
  non_positive: "No trend line: a year at zero or below breaks it.",
  poor_fit: "No trend line: the past years jump around too much to fit one.",
  out_of_range: "No trend line: the model gave a value out of range.",
};
type ForecastReason = keyof typeof FORECAST_REASONS;

type Detail = {
  symbol: string;
  beta: Beta | null;
  quote: DisplayPrice;
  stats: Record<string, number | null>;
  returns: Record<string, number | null>;
  signals: string[];
  corporate_actions: CorporateAction[];
  fundamentals: Fundamentals | null;
  scorecard: Scorecard | null;
  red_flags: RedFlags | null;
  forecast: {
    revenue: ForecastSeries | null;
    eps: ForecastSeries | null;
    reasons: { revenue: ForecastReason | null; eps: ForecastReason | null };
  } | null;
};

const price = rupee;
const percentValue = percent;
const STATS: [string, string, (v: number) => string][] = [
  ["high_52w", "52-week high", price],
  ["low_52w", "52-week low", price],
  ["dist_high_52w_pct", "From 52-week high", percentValue],
  ["dist_low_52w_pct", "From 52-week low", percentValue],
  ["sma_20", "20-day average", price],
  ["sma_50", "50-day average", price],
  ["sma_200", "200-day average", price],
  ["ema_20", "20-day EMA", price],
  ["rsi_14", "RSI (14)", plain],
  ["macd", "MACD", plain],
  ["macd_signal", "MACD signal", plain],
  ["avg_volume_20d", "Avg volume (20d)", countShort],
  ["volume_spike_ratio", "Volume vs average", formatMultiple],
  ["volatility_20d", "Volatility (20d, yearly)", percentValue],
  ["atr_14", "ATR (14)", price],
  ["turnover", "Turnover", rupeeShort],
];

/** Stats split by hairlines, not boxed: the page itself is the surface. */
function KeyStats({ stats }: { stats: Detail["stats"] }) {
  return (
    <section className="stock-stats-section">
      <h2 className="section-head">Key stats</h2>
      <dl className="stock-stats">
        {STATS.map(([key, label, format]) => {
          const value = stats[key];
          return (
            <div key={key}>
              <dt>{label}</dt>
              <dd>{value == null ? "—" : format(value)}</dd>
            </div>
          );
        })}
      </dl>
    </section>
  );
}

/** Six pillars, each a tap-to-open row with its plain-English why; one big overall numeral. */
function ScorecardBlock({ card, flags }: { card: Scorecard; flags: RedFlags | null }) {
  return (
    <section className="stock-scorecard" aria-labelledby="stock-scorecard-heading">
      <h2 id="stock-scorecard-heading" className="section-head">Scorecard</h2>
      <div className="stock-scorecard-top">
        <p className="stock-scorecard-overall">
          <span className="stock-scorecard-number">{card.overall == null ? "—" : card.overall.toFixed(1)}</span>
          <span className="stock-scorecard-out">/ 10</span>
        </p>
        <div>
          <p className="stock-scorecard-word">{scoreWord(card.overall)}</p>
          <p className="muted">{peerLine(card)}</p>
        </div>
      </div>
      <ul className="stock-pillars">
        {card.pillars.map((pillar) => {
          const why = pillarWhy(pillar);
          const isFlags = pillar.id === "red_flags";
          const failed = isFlags && flags ? failedChecks(flags) : [];
          return (
            <li key={pillar.id}>
              <details>
                <summary>
                  <span className="stock-pillar-name">{PILLAR_LABELS[pillar.id]}</span>
                  <span className="stock-pillar-bar" aria-hidden="true">
                    <span style={{ width: `${(pillar.score ?? 0) * 10}%` }} />
                  </span>
                  <span className="stock-pillar-score">
                    {pillar.score == null ? "Not enough data" : pillar.score.toFixed(1)}
                  </span>
                </summary>
                <div className="stock-pillar-why">
                  {isFlags && flags ? (
                    <>
                      <p><strong>{healthLine(flags)}</strong> on the Piotroski checks.</p>
                      {failed.length ? (
                        <ul>{failed.map((text) => <li key={text}>{text}</li>)}</ul>
                      ) : (
                        <p>No failed checks.</p>
                      )}
                    </>
                  ) : why.length ? (
                    <ul>{why.map((text) => <li key={text}>{text}</li>)}</ul>
                  ) : (
                    <p>Not enough data for this pillar.</p>
                  )}
                </div>
              </details>
            </li>
          );
        })}
      </ul>
      <p className="muted stock-scorecard-note">
        Scores rank this stock against its peers on stored data. Not investment advice, not SEBI registered.
      </p>
    </section>
  );
}

/** Company numbers in three hairline groups; stocks outside the Nifty 500 say so plainly. */
function FundamentalsBlock({ fundamentals }: { fundamentals: Fundamentals | null }) {
  if (!fundamentals) {
    return (
      <section className="stock-fundamentals" aria-labelledby="stock-fundamentals-heading">
        <h2 id="stock-fundamentals-heading" className="section-head">Fundamentals</h2>
        <p className="muted">No fundamentals for this stock. They cover Nifty 500 companies only.</p>
      </section>
    );
  }
  const note = currencyNote(fundamentals);
  return (
    <section className="stock-fundamentals" aria-labelledby="stock-fundamentals-heading">
      <h2 id="stock-fundamentals-heading" className="section-head">Fundamentals</h2>
      <p className="muted stock-fundamentals-fresh">{freshness(fundamentals)}</p>
      <div className="stock-fundamentals-groups">
        {fundamentalsGroups(fundamentals).map((group) => (
          <div key={group.label}>
            <h3 className="stock-fundamentals-group">{group.label}</h3>
            <dl className="stock-stats">
              {group.rows.map((row) => (
                <div key={row.key}>
                  <dt>{row.label}</dt>
                  <dd>
                    {row.value}
                    {row.sectorAverage && <small className="muted">{row.sectorAverage}</small>}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
      </div>
      {note && <p className="muted">{note}</p>}
    </section>
  );
}

function ForecastBlock({ forecast }: { forecast: NonNullable<Detail["forecast"]> }) {
  const metrics = ["revenue", "eps"] as const;
  return (
    <Tile tone="ink" className="stock-forecast">
      <h2 className="tile-head">Revenue and EPS forecast</h2>
      <>
          <p>Model estimate, not analyst view</p>
          <div className="stock-forecast-series">
            {metrics.map((metric) => {
              const series = forecast[metric];
              const format = metric === "revenue" ? countShort : plain;
              const title = metric === "revenue" ? "Revenue" : "EPS";
              if (!series) {
                const reason = forecast.reasons[metric];
                return (
                  <div key={metric}>
                    <h3 className="stock-fundamentals-group">{title}</h3>
                    <p>{reason ? FORECAST_REASONS[reason] : "No trend line."}</p>
                  </div>
                );
              }
              return (
                <div key={metric}>
                  <h3 className="stock-fundamentals-group">
                    {title}
                    {series.financial_currency && ` (${series.financial_currency})`}
                  </h3>
                  <dl className="stock-stats">
                    {series.past.map(({ period_end, value }) => (
                      <div key={period_end}>
                        <dt><time dateTime={period_end}>{exDate.format(new Date(period_end))}</time></dt>
                        <dd>{format(value)}</dd>
                      </div>
                    ))}
                    {series.projected.map(({ year, value }) => (
                      <div key={year}>
                        <dt>{year} estimate</dt>
                        <dd>{format(value)}</dd>
                      </div>
                    ))}
                  </dl>
                  <p className="stock-fundamentals-fresh">
                    Implied annual growth {percentChange(series.yearly_growth * 100)}
                    {" · "}R² {percent(series.r_squared * 100)}
                  </p>
                </div>
              );
            })}
          </div>
      </>
    </Tile>
  );
}

function Returns({ returns }: { returns: Detail["returns"] }) {
  return (
    <Tile tone="mid" className="stock-returns">
      <h2 className="tile-head">Returns</h2>
      <dl>
        {Object.entries(returns).map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd><Change value={value} format={percentChange} /></dd>
          </div>
        ))}
      </dl>
    </Tile>
  );
}

function Signals({ signals }: { signals: string[] }) {
  return (
    <Tile tone="ink" className="stock-signals">
      <h2 className="tile-head">Signals</h2>
      {signals.length ? (
        <ul>{signals.map((text) => <li key={text}>{text}</li>)}</ul>
      ) : (
        <p>Not enough history for signals yet.</p>
      )}
      <p className="stock-signals-note">Signals describe the current state of the data. They are not advice.</p>
    </Tile>
  );
}

function WatchlistToggle({ symbol }: { symbol: string }) {
  const [watched, setWatched] = useState<boolean | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    loadWatchlist(controller.signal, false)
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
      <button className="btn" type="button" disabled={watched == null || saving} onClick={toggle}>
        {watched == null ? "Watchlist" : watched ? "Remove from watchlist" : "Add to watchlist"}
      </button>
      {error && <State kind="error">{error}</State>}
    </div>
  );
}

function StockDetails({ symbol }: { symbol: string }) {
  const [detail, setDetail] = useState<Detail | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/stocks/${encodeURIComponent(symbol)}`, { signal: controller.signal })
      .then((response) => (response.ok ? response.json() : null))
      .then((data: Detail | null) => {
        if (!controller.signal.aborted) setDetail(data);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [symbol]);

  const [range, setRange] = useState<ChartRange>("1Y");
  const [candles, setCandles] = useState(false);
  const [stock, setStock] = useState<StockBars | null>(null);
  const [pending, setPending] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    async function loadBars() {
      try {
        const response = await fetch(`/api/stocks/${encodeURIComponent(symbol)}/bars?range=5Y`, {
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
  }, [symbol]);

  const quote = detail?.quote;
  const change = quote?.change;
  const percent = quote?.change_pct;

  const months = CHART_RANGES.find((option) => option.label === range)?.months ?? null;
  const shownBars = stock ? sliceBars(stock.bars, months) : [];

  return (
    <section className="stock-page">
      <div className="stock-top">
        <Tile tone="deep" className="stock-hero">
          <h1 className="stock-name">{stock?.name || stock?.symbol || symbol}</h1>
          {stock?.name && stock.name !== stock.symbol && <p className="stock-symbol">{stock.symbol}</p>}
          {quote && (
            <div className="stock-quote">
              <p className="stock-quote-label"><QuoteLabel quote={quote} /></p>
              {quote.price == null ? <p className="stock-price-missing">—</p> : (
                <SplitFlapText className="stock-flap" text={rupee(quote.price)} charset="0123456789,.₹" loop={false}
                  align="left" padTo={rupee(quote.price).length} flipsPerChar={4} stagger={0.05}
                  tileColor="var(--b-ink)" textColor="var(--b-cream)" tileRadius={4} gap={3}
                  fontSize="clamp(1.75rem, 5vw, 2.75rem)" />
              )}
              <p className="stock-day-change">
                <Change
                  value={change}
                  format={(amount) => percent == null ? rupeeChange(amount) : `${rupeeChange(amount)} (${percentChange(percent)})`}
                /> today
              </p>
            </div>
          )}
          <StockBeta beta={detail?.beta} />
          {stock && <WatchlistToggle symbol={stock.symbol} />}
        </Tile>
        {detail && <Returns returns={detail.returns} />}
      </div>
      {(stock || pending) && (
        <section className="stock-chart-section" aria-label="Price chart">
          <div className="stock-chart-controls">
            <div role="group" aria-label="Chart range">
              {CHART_RANGES.map((option) => {
                const reason = stock ? rangeDisabledReason(stock.bars, option.months) : null;
                return (
                  <button
                    key={option.label}
                    type="button"
                    className="btn btn-sm"
                    aria-pressed={range === option.label}
                    disabled={reason != null}
                    title={reason ?? undefined}
                    onClick={() => setRange(option.label)}
                  >
                    {option.label}
                  </button>
                );
              })}
            </div>
            <div role="group" aria-label="Chart type">
              <button type="button" className="btn btn-sm" aria-pressed={!candles} onClick={() => setCandles(false)}>
                Line
              </button>
              <button type="button" className="btn btn-sm" aria-pressed={candles} onClick={() => setCandles(true)}>
                Candles
              </button>
            </div>
          </div>
          <div className="stock-chart-body" aria-busy={pending}>
            {pending && <State kind="loading">Loading prices…</State>}
            {!pending && !error && stock && (stock.bars.length ? (
              <StockChart bars={shownBars} candles={candles} />
            ) : (
              <State kind="empty">No prices stored yet.</State>
            ))}
            {error && <State kind="error">{error}</State>}
          </div>
        </section>
      )}
      {stock && <StockComparison symbol={stock.symbol} />}
      {stock && stock.bars.length > 0 && <StockSip key={stock.symbol} bars={stock.bars} />}
      {detail && (
        <div className="stock-detail">
          <KeyStats stats={detail.stats} />
          <Signals signals={detail.signals} />
        </div>
      )}
      {detail?.scorecard && <ScorecardBlock card={detail.scorecard} flags={detail.red_flags} />}
      {detail && <FundamentalsBlock fundamentals={detail.fundamentals ?? null} />}
      {detail && <StockPeers symbol={detail.symbol} />}
      {detail && <StockStatements symbol={detail.symbol} />}
      {detail && <StockNews symbol={detail.symbol} />}
      {detail?.forecast && <ForecastBlock forecast={detail.forecast} />}
      {error && !stock && <State kind="error">{error}</State>}
      {stock && (
        <section className="stock-actions" aria-labelledby="stock-actions-heading">
          <h2 id="stock-actions-heading" className="section-head">Recent corporate actions</h2>
          {stock.corporate_actions.length ? (
            <ul>
              {stock.corporate_actions.map((action) => (
                <li key={JSON.stringify([action.ex_date, action.kind, action.purpose])}>
                  <div>
                    <strong>{ACTION_LABELS[action.kind]}</strong>
                    {action.purpose && <p>{action.purpose}</p>}
                    {(action.kind === "other" || action.kind === "dividend") && (
                      <p className="muted">Prices not adjusted for this event.</p>
                    )}
                  </div>
                  <div className="muted">
                    Ex-date{" "}
                    <time dateTime={action.ex_date}>{exDate.format(new Date(action.ex_date))}</time>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">No recent corporate actions.</p>
          )}
        </section>
      )}
    </section>
  );
}

export default function Stock() {
  const { symbol = "" } = useParams();
  return <StockDetails key={symbol} symbol={symbol} />;
}
