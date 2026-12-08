import { useEffect, useState } from "react";
import { Link } from "react-router";
import { percent, percentChange, rupee } from "../numbers";
import { QuoteLabel } from "../QuoteLabel";
import { Change, State, Tile } from "../ui";
import UpcomingEvents from "./UpcomingEvents";
import WatchlistNews from "./WatchlistNews";
import {
  loadWatchlist,
  removeFromWatchlist,
  saveWatchlistOrder,
  type WatchlistRow,
} from "../watchlist";

const columns = [
  { field: "symbol", label: "Symbol" },
  { field: "name", label: "Company" },
  { field: "price", label: "Price" },
  { field: "change_pct", label: "Day change" },
  { field: "position_52w_pct", label: "52-week position" },
  { field: "score", label: "Score" },
] as const;
type Field = (typeof columns)[number]["field"];
type Sort = { field: Field; ascending: boolean };


function sortValue(row: WatchlistRow, field: Field) {
  return field === "price" || field === "change_pct" ? row.quote?.[field] : row[field];
}

function compareRows(a: WatchlistRow, b: WatchlistRow, sort: Sort) {
  const left = sortValue(a, sort.field);
  const right = sortValue(b, sort.field);
  if (left == null) return right == null ? 0 : 1;
  if (right == null) return -1;
  const comparison = typeof left === "number" && typeof right === "number"
    ? left - right
    : String(left).localeCompare(String(right));
  return sort.ascending ? comparison : -comparison;
}

/** Today across the list: how many moved each way, and the best and worst mover. */
function Today({ rows }: { rows: WatchlistRow[] }) {
  const moved = rows.filter((row) => row.quote?.change_pct != null);
  if (moved.length === 0) return null;
  const sorted = [...moved].sort((a, b) => b.quote!.change_pct! - a.quote!.change_pct!);
  const up = moved.filter((row) => row.quote!.change_pct! > 0).length;
  const down = moved.filter((row) => row.quote!.change_pct! < 0).length;
  const best = sorted[0];
  const worst = sorted[sorted.length - 1];
  const mover = (row: WatchlistRow) => (
    <>
      <p className="today-symbol"><Link to={`/stock/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link></p>
      <p className="today-change"><Change value={row.quote!.change_pct} format={percentChange} /></p>
    </>
  );
  return (
    <div className="watchlist-today">
      <Tile tone="deep" className="today-count">
        <h2 className="tile-head">Today on your list</h2>
        <dl className="big-counts">
          <div><dt>up</dt><dd className="change change-up">{up}</dd></div>
          <div><dt>down</dt><dd className="change change-down">{down}</dd></div>
          <div><dt>flat</dt><dd>{moved.length - up - down}</dd></div>
        </dl>
      </Tile>
      <Tile tone="mid" className="today-mover">
        <h2 className="tile-head">Best today</h2>
        {mover(best)}
      </Tile>
      {sorted.length > 1 && <Tile tone="ink" className="today-mover">
        <h2 className="tile-head">Worst today</h2>
        {mover(worst)}
      </Tile>}
    </div>
  );
}

export default function Watchlist() {
  const [rows, setRows] = useState<WatchlistRow[] | null>(null);
  const [sort, setSort] = useState<Sort | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    loadWatchlist(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setRows(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("Watchlist is unavailable.");
      });
    return () => controller.abort();
  }, []);

  async function save(nextRows: WatchlistRow[], change: () => Promise<void>) {
    setSaving(true);
    setError(null);
    try {
      await change();
      setRows(nextRows);
    } catch {
      setError("Could not update the watchlist.");
    } finally {
      setSaving(false);
    }
  }

  function move(index: number, offset: number) {
    if (!rows) return;
    const nextRows = [...rows];
    const [row] = nextRows.splice(index, 1);
    nextRows.splice(index + offset, 0, row);
    void save(nextRows, () => saveWatchlistOrder(nextRows.map(({ symbol }) => symbol)));
  }

  const visibleRows = rows && sort ? [...rows].sort((a, b) => compareRows(a, b, sort)) : rows ?? [];

  return (
    <section className="watchlist-page">
      <header className="page-head">
        <h1>Watchlist</h1>
        {rows && rows.length > 0 && <p className="muted">{rows.length} {rows.length === 1 ? "stock" : "stocks"}</p>}
      </header>
      {error && <State kind="error">{error}</State>}
      {!rows && !error && <State kind="loading">Loading watchlist…</State>}
      {rows?.length === 0 && <State kind="empty">Search for a stock to add it from its stock page.</State>}
      {rows && visibleRows && visibleRows.length > 0 && (
        <>
          <Today rows={rows} />
          {sort && (
            <button className="btn watchlist-reset" type="button" onClick={() => setSort(null)}>
              Show saved order
            </button>
          )}
          <div className="table-wrap">
            <table className="data-table" aria-label="Watched stocks">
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
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.map((row, index) => {
                  const quote = row.quote;
                  const change = quote?.change_pct;
                  return (
                    <tr key={row.symbol}>
                      <th scope="row"><Link to={`/stock/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link></th>
                      <td>{row.name ?? "—"}</td>
                      <td>
                        {quote?.price == null ? "—" : rupee(quote.price)}
                        {quote?.price != null && <div className="muted"><QuoteLabel quote={quote} /></div>}
                      </td>
                      <td><Change value={change} format={percentChange} /></td>
                      <td>{row.position_52w_pct == null ? "—" : percent(row.position_52w_pct)}</td>
                      <td>{row.score == null ? "—" : row.score.toFixed(1)}</td>
                      <td>
                        <div className="watchlist-actions">
                          {!sort && (
                            <>
                              <button
                                className="btn btn-ghost"
                                type="button"
                                aria-label={`Move ${row.symbol} up`}
                                disabled={saving || index === 0}
                                onClick={() => move(index, -1)}
                              >
                                ↑
                              </button>
                              <button
                                className="btn btn-ghost"
                                type="button"
                                aria-label={`Move ${row.symbol} down`}
                                disabled={saving || index === visibleRows.length - 1}
                                onClick={() => move(index, 1)}
                              >
                                ↓
                              </button>
                            </>
                          )}
                          <button
                            className="btn btn-ghost"
                            type="button"
                            aria-label={`Remove ${row.symbol}`}
                            disabled={saving}
                            onClick={() => void save(
                              rows.filter(({ symbol }) => symbol !== row.symbol),
                              () => removeFromWatchlist(row.symbol),
                            )}
                          >
                            Remove
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
      <UpcomingEvents />
      <WatchlistNews />
    </section>
  );
}
