import { hierarchy, treemap, treemapSlice, treemapSquarify } from "d3-hierarchy";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Link } from "react-router";
import { direction, percentChange, plain } from "../numbers";
import { State } from "../ui";
import "./sector-heatmap.css";

type Sector = { sector: string; day_change_pct: number; stock_count: number };
type SectorNode = { children: Sector[] } | Sector;

function SectorTreemap({ sectors }: { sectors: Sector[] }) {
  const container = useRef<HTMLUListElement>(null);
  const [width, setWidth] = useState(0);

  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const columns = Math.max(1, Math.floor(width / 180));
  const height = Math.ceil(sectors.length / columns) * 112;
  const root = hierarchy<SectorNode>({ children: sectors })
    .sum((node) => "sector" in node ? 1 : 0);
  const leaves = width > 0 ? treemap<SectorNode>()
    .tile(columns === 1 ? treemapSlice : treemapSquarify)
    .size([width, height])
    .paddingInner(4)(root).leaves() : [];

  return (
    <ul ref={container} className="sector-heatmap-map" role="list" style={{ height }}>
      {leaves.map(({ data, x0, x1, y0, y1 }) => {
        if (!("sector" in data)) return null;
        const { sector, day_change_pct: change, stock_count: count } = data;
        const style = {
          left: x0,
          top: y0,
          width: x1 - x0,
          height: y1 - y0,
          "--sector-tint": `${Math.min(30, 12 + Math.abs(change) * 6)}%`,
        } as CSSProperties;
        return (
          <li key={sector} className={`sector-heatmap-tile sector-heatmap-${direction(change)}`} style={style}>
            <strong>{sector}</strong>
            <span className="sector-heatmap-change">{percentChange(change)}</span>
            <span className="sector-heatmap-count">{plain(count)} {count === 1 ? "stock" : "stocks"}</span>
          </li>
        );
      })}
    </ul>
  );
}

export default function SectorHeatmap({ asOf }: { asOf: string | null }) {
  const [sectors, setSectors] = useState<Sector[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!asOf) return;
    const controller = new AbortController();
    fetch(`/api/sector-heatmap?as_of=${encodeURIComponent(asOf)}`, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error();
        return response.json() as Promise<{ sectors: Sector[] }>;
      })
      .then(({ sectors }) => { if (!controller.signal.aborted) setSectors(sectors); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [asOf]);

  return (
    <section className="sector-heatmap" aria-labelledby="sector-heatmap-title">
      <h2 id="sector-heatmap-title" className="section-head">Sector heatmap</h2>
      {!asOf ? <State kind="empty">Waiting for daily share prices.</State>
        : failed ? <State kind="error">Sector heatmap is unavailable.</State>
        : sectors === null ? <State kind="loading">Loading sector heatmap…</State>
        : sectors.length === 0 ? (
          <State kind="empty">
            No stocks have both a sector and a day change for this session. See{" "}
            <Link to="/settings">Settings</Link> for how to load the optional Nifty index lists
            that supply sector labels.
          </State>
        ) : (
          <>
            <p className="muted">Average day change, with each counted stock weighted equally.</p>
            <SectorTreemap sectors={sectors} />
          </>
        )}
    </section>
  );
}
