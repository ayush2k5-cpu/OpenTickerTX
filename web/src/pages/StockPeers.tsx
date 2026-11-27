import { useEffect, useState } from "react";
import { Link } from "react-router";
import { formatGrowthPercent, formatMarketCap, formatMultiple, formatRatioPercent } from "../fundamentals";
import { rupee } from "../numbers";
import { State } from "../ui";

const metrics = [
  { field: "price", label: "Close price", format: rupee },
  { field: "market_cap", label: "Market cap", format: formatMarketCap },
  { field: "pe", label: "P/E", format: formatMultiple },
  { field: "revenue_growth_1y", label: "Revenue growth (1y)", format: formatGrowthPercent },
  { field: "roe", label: "ROE", format: formatRatioPercent },
  { field: "debt_to_equity", label: "Debt to equity", format: formatMultiple },
  { field: "score", label: "Overall score", format: (value: number) => value.toFixed(1) },
] as const;
type Metric = (typeof metrics)[number]["field"];
type Peer = { symbol: string; name: string | null } & Record<Metric, number | null>;
type PeerResponse = { peers: Peer[]; reason: string | null };
type Sort = { field: keyof Peer; ascending: boolean };
const columns = [
  { field: "symbol", label: "Symbol" },
  { field: "name", label: "Company" },
  ...metrics,
] as const;

function comparePeers(a: Peer, b: Peer, { field, ascending }: Sort) {
  const left = a[field];
  const right = b[field];
  if (left == null) return right == null ? 0 : 1;
  if (right == null) return -1;
  const comparison = typeof left === "number" && typeof right === "number"
    ? left - right
    : String(left).localeCompare(String(right));
  return ascending ? comparison : -comparison;
}

export default function StockPeers({ symbol }: { symbol: string }) {
  const [data, setData] = useState<PeerResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [sort, setSort] = useState<Sort | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/stocks/${encodeURIComponent(symbol)}/peers`, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error("Peer comparison request failed");
        return response.json();
      })
      .then((result: PeerResponse) => {
        if (!controller.signal.aborted) setData(result);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [symbol]);

  const peers = data?.peers ?? [];
  const rows = sort ? [...peers].sort((a, b) => comparePeers(a, b, sort)) : peers;

  return (
    <section className="stock-peers" aria-labelledby="stock-peers-heading">
      <h2 id="stock-peers-heading" className="section-head">Peer comparison</h2>
      {failed && <State kind="error">Peer comparison is unavailable.</State>}
      {!failed && !data && <State kind="loading">Loading peers…</State>}
      {data && !rows.length && <State kind="empty">{data.reason ?? "No peers available."}</State>}
      {rows.length > 0 && (
        <div className="table-wrap" role="region" aria-labelledby="stock-peers-heading" tabIndex={0}>
          <table className="data-table" aria-labelledby="stock-peers-heading">
            <thead>
              <tr>
                {columns.map(({ field, label }) => (
                  <th
                    key={field}
                    scope="col"
                    aria-sort={sort?.field === field ? (sort.ascending ? "ascending" : "descending") : undefined}
                  >
                    <button
                      className="btn"
                      type="button"
                      onClick={() => setSort({ field, ascending: sort?.field !== field || !sort.ascending })}
                    >
                      {label}
                      {sort?.field === field && <span aria-hidden="true"> {sort.ascending ? "↑" : "↓"}</span>}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.symbol} className={row.symbol === symbol ? "stock-peers-current" : undefined}>
                  <th scope="row">
                    <Link to={`/stock/${encodeURIComponent(row.symbol)}`} aria-current={row.symbol === symbol ? "page" : undefined}>
                      {row.symbol}
                    </Link>
                  </th>
                  <td>{row.name ?? "—"}</td>
                  {metrics.map(({ field, format }) => {
                    const value = row[field];
                    return <td key={field}>{value == null ? "—" : format(value)}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
