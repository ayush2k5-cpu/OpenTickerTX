import { useEffect, useRef, useState } from "react";
import { createChart, LineSeries, LineStyle } from "lightweight-charts";
import { token, useTheme } from "../design/theme";
import { formatDay } from "../format";
import { plain } from "../numbers";
import { State } from "../ui";
import "./stock-comparison.css";

const RANGES = ["3M", "6M", "1Y", "3Y", "All"] as const;
type Range = (typeof RANGES)[number];
type Comparison = {
  dates: string[];
  series: { symbol: string; values: (number | null)[] }[];
};
type Request = { range: Range; peers: string[] | null };
type Result = { request: Request; data: Comparison | null };
type Instrument = { symbol: string; name: string | null };

const LINE_STYLES = [
  { colour: "c-accent", line: LineStyle.Solid, swatch: "solid" },
  { colour: "c-text", line: LineStyle.Solid, swatch: "solid" },
  { colour: "c-up", line: LineStyle.Dashed, swatch: "dashed" },
  { colour: "c-down", line: LineStyle.Dotted, swatch: "dotted" },
  { colour: "c-text-muted", line: LineStyle.LargeDashed, swatch: "dashed" },
] as const;

function ComparisonChart({ data }: { data: Comparison }) {
  const container = useRef<HTMLDivElement>(null);
  const theme = useTheme();
  const [hovered, setHovered] = useState<number | null>(null);
  const { dates, series } = data;
  const selected = hovered ?? dates.length - 1;

  useEffect(() => {
    if (!container.current) return;
    const border = token("c-border");
    const chart = createChart(container.current, {
      autoSize: true,
      layout: {
        background: { color: token("c-bg") },
        textColor: token("c-text-muted"),
        fontFamily: token("font-sans"),
        attributionLogo: true,
      },
      grid: { vertLines: { visible: false }, horzLines: { color: border } },
      rightPriceScale: { borderColor: border },
      timeScale: { borderColor: border, minBarSpacing: 0.05 },
      handleScroll: false,
      handleScale: false,
    });

    series.forEach(({ values }, index) => {
      if (values[0] == null) return;
      const style = LINE_STYLES[index];
      chart.addSeries(LineSeries, {
        color: token(style.colour),
        lineStyle: style.line,
        lineWidth: index === 0 ? 3 : 2,
        priceLineVisible: false,
        lastValueVisible: false,
        pointMarkersVisible: values.filter((value) => value != null).length === 1,
        priceFormat: { type: "price", precision: 1, minMove: 0.1 },
      }).setData(dates.map((time, i) => {
        const value = values[i];
        return value == null ? { time } : { time, value };
      }));
    });
    chart.timeScale().subscribeSizeChange(() => chart.timeScale().fitContent());
    chart.timeScale().fitContent();
    const indexes = new Map(dates.map((day, i) => [day, i]));
    chart.subscribeCrosshairMove(({ time }) => setHovered(indexes.get(String(time)) ?? null));
    return () => chart.remove();
  }, [dates, series, theme]);

  return (
    <figure className="stock-comparison-figure">
      <figcaption>
        <p className="muted">Adjusted closing prices start at 100 on {formatDay(dates[0])}.</p>
        <p>Values on {formatDay(dates[selected])}</p>
        <ul className="stock-comparison-legend">
          {series.map(({ symbol, values }, index) => {
            const value = values[selected];
            return (
              <li key={symbol}>
                {values[0] != null && (
                  <span
                    className="stock-comparison-swatch"
                    aria-hidden="true"
                    style={{ color: `var(--${LINE_STYLES[index].colour})`, borderTopStyle: LINE_STYLES[index].swatch }}
                  />
                )}
                {symbol} <strong>{values[0] == null ? "No history" : value == null ? "—" : plain(value)}</strong>
              </li>
            );
          })}
        </ul>
      </figcaption>
      <div
        className="stock-comparison-chart"
        ref={container}
        role="img"
        aria-label="Stock, peer and Nifty 50 closing prices indexed to 100"
      />
    </figure>
  );
}

function PeerPicker({ symbol, peers, onChange }: {
  symbol: string;
  peers: string[];
  onChange: (peers: string[]) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [slot, setSlot] = useState(0);
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<{ term: string; matches: Instrument[] | null } | null>(null);
  const term = query.trim();
  const current = result?.term === term ? result : null;
  const matches = current?.matches?.filter((match) =>
    match.symbol !== symbol && !peers.includes(match.symbol),
  );

  useEffect(() => {
    if (!term) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const response = await fetch(`/api/search?${new URLSearchParams({ q: term })}`, {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("Peer search failed");
        const matches: Instrument[] = await response.json();
        if (!controller.signal.aborted) setResult({ term, matches });
      } catch {
        if (!controller.signal.aborted) setResult({ term, matches: null });
      }
    }, 180);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [term]);

  function select(replacement: string) {
    const next = [...peers];
    next[slot] = replacement;
    setQuery("");
    setResult(null);
    onChange(next);
    input.current?.focus();
  }

  return (
    <div className="stock-comparison-picker">
      <label>
        Peer to replace
        <select className="search" value={slot} onChange={(event) => setSlot(Number(event.target.value))}>
          {peers.map((peer, i) => <option key={peer} value={i}>{peer}</option>)}
          {peers.length < 3 && <option value={peers.length}>Add a peer</option>}
        </select>
      </label>
      <label>
        Search for a peer
        <input
          ref={input}
          className="search"
          type="search"
          placeholder="Symbol or name"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Escape") setQuery("");
            if (event.key === "Enter" && !event.nativeEvent.isComposing && matches?.length === 1) {
              select(matches[0].symbol);
            }
          }}
        />
      </label>
      {term && (
        matches?.length ? (
          <ul className="stock-comparison-matches" aria-label="Matching stocks">
            {matches.map(({ symbol, name }) => (
              <li key={symbol}>
                <button className="btn" type="button" onClick={() => select(symbol)}>
                  <strong>{symbol}</strong>{name && name !== symbol && <span>{name}</span>}
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted" role="status">
            {!current ? "Searching…" : current.matches ? "No other stocks found." : "Search unavailable."}
          </p>
        )
      )}
    </div>
  );
}

export default function StockComparison({ symbol }: { symbol: string }) {
  const [request, setRequest] = useState<Request>({ range: "1Y", peers: null });
  const [result, setResult] = useState<Result | null>(null);
  const current = result?.request === request ? result : null;
  const peers = request.peers ?? result?.data?.series.slice(2).map((line) => line.symbol);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ range: request.range.toUpperCase() });
    for (const peer of request.peers ?? []) params.append("peers", peer);
    fetch(`/api/stocks/${encodeURIComponent(symbol)}/comparison?${params}`, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error("Price comparison request failed");
        return response.json();
      })
      .then((data: Comparison) => {
        if (!controller.signal.aborted) setResult({ request, data });
      })
      .catch(() => {
        if (!controller.signal.aborted) setResult({ request, data: null });
      });
    return () => controller.abort();
  }, [request, symbol]);

  return (
    <section className="stock-comparison" aria-labelledby="stock-comparison-heading">
      <h2 id="stock-comparison-heading" className="section-head">Price comparison</h2>
      <div className="stock-chart-controls">
        <div role="group" aria-label="Comparison range">
          {RANGES.map((range) => (
            <button
              key={range}
              className="btn btn-sm"
              type="button"
              aria-pressed={range === request.range}
              onClick={() => {
                if (range !== request.range) setRequest({ ...request, range });
              }}
            >
              {range}
            </button>
          ))}
        </div>
      </div>
      {peers && <PeerPicker symbol={symbol} peers={peers} onChange={(peers) => setRequest({ ...request, peers })} />}
      <div aria-busy={!current}>
        {!current ? <State kind="loading">Loading comparison…</State>
          : !current.data ? <State kind="error">Price comparison is unavailable.</State>
          : current.data.dates.length ? <ComparisonChart data={current.data} />
          : <State kind="empty">No shared price history for this range.</State>}
      </div>
    </section>
  );
}
