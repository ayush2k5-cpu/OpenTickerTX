import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  OP_LABELS,
  addDraft,
  loadFields,
  nextSort,
  opsFor,
  removeDraft,
  runScreen,
  toDefinition,
  updateDraft,
  type Draft,
  type Op,
  type ScreenField,
  type ScreenResult,
  type Sort,
} from "../screener";
import { addToWatchlist, loadWatchlist } from "../watchlist";

const GROUPS = [
  { id: "price", label: "Price" },
  { id: "volume", label: "Volume" },
  { id: "technical", label: "Technical" },
] as const;
const DEBOUNCE_MS = 300;
const plain = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

function cell(value: unknown): string {
  if (value == null) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return typeof value === "number" ? plain.format(value) : String(value);
}

export default function Screener() {
  const navigate = useNavigate();
  const [fields, setFields] = useState<ScreenField[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [sort, setSort] = useState<Sort | null>(null);
  const [result, setResult] = useState<ScreenResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [watched, setWatched] = useState<Set<string>>(new Set());
  const [adding, setAdding] = useState<string | null>(null);

  const byId = useMemo(() => new Map(fields.map((f) => [f.id, f])), [fields]);

  useEffect(() => {
    const controller = new AbortController();
    loadFields(controller.signal)
      .then(setFields)
      .catch(() => !controller.signal.aborted && setError("Screener is unavailable."));
    loadWatchlist(controller.signal)
      .then((rows) => setWatched(new Set(rows.map((r) => r.symbol))))
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  // Rerun on every change so the match count follows the filters.
  useEffect(() => {
    if (fields.length === 0) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      runScreen(toDefinition(drafts, sort), controller.signal)
        .then((r) => {
          setResult(r);
          setError(null);
        })
        .catch(() => !controller.signal.aborted && setError("Could not run the screen."));
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [fields, drafts, sort]);

  async function watch(symbol: string) {
    setAdding(symbol);
    try {
      await addToWatchlist(symbol);
      setWatched((prev) => new Set(prev).add(symbol));
    } catch {
      setError("Could not add to the watchlist.");
    } finally {
      setAdding(null);
    }
  }

  const columns = [
    { id: "symbol", label: "Symbol" },
    { id: "name", label: "Company" },
    ...(result?.columns ?? []).map((id) => ({ id, label: byId.get(id)?.label ?? id })),
  ];

  return (
    <section className="screener-page">
      <h1>Screener</h1>
      <p className="muted">All NSE equities. Every filter below must match.</p>
      {error && <p role="alert">{error}</p>}

      <div className="screener-layout">
        <aside className="screener-picker" aria-label="Filter picker">
          {GROUPS.map((group) => (
            <div key={group.id}>
              <h2>{group.label}</h2>
              <ul>
                {fields
                  .filter((f) => f.group === group.id)
                  .map((f) => (
                    <li key={f.id}>
                      <button
                        className="watchlist-button"
                        type="button"
                        onClick={() => setDrafts((prev) => addDraft(prev, f))}
                      >
                        + {f.label}
                      </button>
                      <span className="muted"> {f.description}</span>
                    </li>
                  ))}
              </ul>
            </div>
          ))}
        </aside>

        <div className="screener-main">
          <ul className="screener-conditions" aria-label="Active filters">
            {drafts.length === 0 && <li className="muted">No filters yet. Pick one from the list.</li>}
            {drafts.map((d) => {
              const field = byId.get(d.field);
              if (!field) return null;
              return (
                <li key={d.id}>
                  <span>{field.label}</span>
                  <select
                    aria-label={`Operator for ${field.label}`}
                    value={d.op}
                    onChange={(e) => setDrafts((prev) => updateDraft(prev, d.id, { op: e.target.value as Op }))}
                  >
                    {opsFor(field).map((op) => (
                      <option key={op} value={op}>
                        {OP_LABELS[op]}
                      </option>
                    ))}
                  </select>
                  {d.op !== "is_true" && (
                    <input
                      type="number"
                      aria-label={`${field.label} value`}
                      value={d.value}
                      onChange={(e) => setDrafts((prev) => updateDraft(prev, d.id, { value: e.target.value }))}
                    />
                  )}
                  {d.op === "between" && (
                    <>
                      <span>and</span>
                      <input
                        type="number"
                        aria-label={`${field.label} upper value`}
                        value={d.valueTo}
                        onChange={(e) => setDrafts((prev) => updateDraft(prev, d.id, { valueTo: e.target.value }))}
                      />
                    </>
                  )}
                  {field.unit && <span className="muted">{field.unit}</span>}
                  <button
                    className="watchlist-button"
                    type="button"
                    aria-label={`Remove ${field.label} filter`}
                    onClick={() => setDrafts((prev) => removeDraft(prev, d.id))}
                  >
                    Remove
                  </button>
                </li>
              );
            })}
          </ul>

          <p role="status">{result ? `${result.count} matches` : "Running screen…"}</p>

          {result && result.rows.length > 0 && (
            <div className="watchlist-panel">
              <table className="watchlist-table" aria-label="Screener results">
                <thead>
                  <tr>
                    {columns.map(({ id, label }) => (
                      <th
                        key={id}
                        scope="col"
                        aria-sort={sort?.field === id ? (sort.ascending ? "ascending" : "descending") : undefined}
                      >
                        <button className="watchlist-button" type="button" onClick={() => setSort(nextSort(sort, id))}>
                          {label}
                          {sort?.field === id && <span aria-hidden="true"> {sort.ascending ? "↑" : "↓"}</span>}
                        </button>
                      </th>
                    ))}
                    <th scope="col">Watchlist</th>
                  </tr>
                </thead>
                <tbody>
                  {result.rows.map((row) => (
                    <tr
                      key={row.symbol}
                      className="screener-row"
                      onClick={() => navigate(`/stock/${encodeURIComponent(row.symbol)}`)}
                    >
                      <th scope="row">
                        <Link to={`/stock/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link>
                      </th>
                      {columns.slice(1).map(({ id }) => (
                        <td key={id}>{cell(row[id])}</td>
                      ))}
                      <td>
                        <button
                          className="watchlist-button"
                          type="button"
                          aria-label={`Add ${row.symbol} to watchlist`}
                          disabled={watched.has(row.symbol) || adding === row.symbol}
                          onClick={(e) => {
                            e.stopPropagation();
                            void watch(row.symbol);
                          }}
                        >
                          {watched.has(row.symbol) ? "Added" : "Add"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
