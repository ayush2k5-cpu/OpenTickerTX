import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import BacktestPanel from "../BacktestPanel";
import {
  OP_LABELS,
  addDraft,
  createSavedScreen,
  definitionToDrafts,
  deleteSavedScreen,
  loadFields,
  loadPresets,
  loadUniverses,
  loadSavedScreens,
  nextSort,
  opsFor,
  removeDraft,
  renameSavedScreen,
  runScreen,
  toDefinition,
  updateDraft,
  type Draft,
  type Op,
  type Preset,
  type SavedScreen,
  type Universe,
  type UniverseId,
  type ScreenField,
  type ScreenResult,
  type Sort,
} from "../screener";
import { plain } from "../numbers";
import { addToWatchlist, loadWatchlist } from "../watchlist";

const GROUPS = [
  { id: "price", label: "Price" },
  { id: "volume", label: "Volume" },
  { id: "technical", label: "Technical" },
  { id: "valuation", label: "Valuation" },
  { id: "growth", label: "Growth" },
  { id: "profitability", label: "Profitability" },
  { id: "score", label: "Score" },
] as const;
const DEBOUNCE_MS = 300;

function cell(value: unknown): string {
  if (value == null) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return typeof value === "number" ? plain(value) : String(value);
}

export default function Screener() {
  const navigate = useNavigate();
  const [fields, setFields] = useState<ScreenField[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [sort, setSort] = useState<Sort | null>(null);
  const [universe, setUniverse] = useState<UniverseId>("all");
  const [universes, setUniverses] = useState<Universe[]>([]);
  const [result, setResult] = useState<ScreenResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [watched, setWatched] = useState<Set<string>>(new Set());
  const [adding, setAdding] = useState<string | null>(null);

  // Presets and saved screens state
  const [presets, setPresets] = useState<Preset[]>([]);
  const [savedScreens, setSavedScreens] = useState<SavedScreen[]>([]);
  const [saveName, setSaveName] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [editingScreenId, setEditingScreenId] = useState<number | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [activeScreenName, setActiveScreenName] = useState<string | null>(null);

  const byId = useMemo(() => new Map(fields.map((f) => [f.id, f])), [fields]);

  useEffect(() => {
    const controller = new AbortController();
    loadFields(controller.signal)
      .then(setFields)
      .catch(() => !controller.signal.aborted && setError("Screener is unavailable."));
    loadWatchlist(controller.signal, false)
      .then((rows) => setWatched(new Set(rows.map((r) => r.symbol))))
      .catch(() => undefined);
    loadUniverses(controller.signal)
      .then(setUniverses)
      .catch(() => undefined);
    loadPresets(controller.signal)
      .then(setPresets)
      .catch(() => undefined);
    loadSavedScreens(controller.signal)
      .then(setSavedScreens)
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  // Rerun on every change so the match count follows the filters.
  useEffect(() => {
    if (fields.length === 0) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      runScreen(toDefinition(drafts, sort, 100, universe), controller.signal)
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
  }, [fields, drafts, sort, universe]);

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

  function handleLoadPreset(preset: Preset) {
    setDrafts(definitionToDrafts(preset.definition));
    setUniverse(preset.definition.universe);
    setSort(preset.definition.sort || null);
    setActiveScreenName(preset.name);
  }

  function handleLoadSavedScreen(saved: SavedScreen) {
    setDrafts(definitionToDrafts(saved.definition));
    setUniverse(saved.definition.universe);
    setSort(saved.definition.sort || null);
    setActiveScreenName(saved.name);
  }

  async function handleSaveScreen(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = saveName.trim();
    if (!trimmed) {
      setError("Screen name cannot be empty.");
      return;
    }
    const definition = toDefinition(drafts, sort, 100, universe);
    try {
      const saved = await createSavedScreen(trimmed, definition);
      setSavedScreens((prev) => [saved, ...prev.filter((s) => s.id !== saved.id)]);
      setSaveName("");
      setIsSaving(false);
      setActiveScreenName(saved.name);
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save screen.");
    }
  }

  async function handleRenameScreen(id: number) {
    const trimmed = renameValue.trim();
    if (!trimmed) {
      setError("Screen name cannot be empty.");
      return;
    }
    try {
      const updated = await renameSavedScreen(id, trimmed);
      setSavedScreens((prev) => prev.map((s) => (s.id === id ? updated : s)));
      if (activeScreenName === savedScreens.find((s) => s.id === id)?.name) {
        setActiveScreenName(updated.name);
      }
      setEditingScreenId(null);
      setRenameValue("");
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to rename screen.");
    }
  }

  async function handleDeleteScreen(id: number, name: string) {
    try {
      await deleteSavedScreen(id);
      setSavedScreens((prev) => prev.filter((s) => s.id !== id));
      if (activeScreenName === name) {
        setActiveScreenName(null);
      }
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to delete screen.");
    }
  }

  const columns = [
    { id: "symbol", label: "Symbol" },
    { id: "name", label: "Company" },
    ...(result?.columns ?? []).map((id) => ({ id, label: byId.get(id)?.label ?? id })),
  ];
  const tested = toDefinition(drafts, null, 100, universe);
  const currentUniverse = universes.find((u) => u.id === universe);
  const unavailable = universes.length > 0 && !currentUniverse;
  const hasIndexOptions = universes.some((u) => u.id !== "all" && u.id !== "watchlist");
  const emptyIndex = universe !== "all" && universe !== "watchlist" && currentUniverse?.count === 0;
  const showIndexNote = universes.length > 0 && (!hasIndexOptions || unavailable || emptyIndex);

  return (
    <section className="screener-page">
      <header className="page-head">
        <div>
          <h1>Screener</h1>
          <p className="muted">Every filter below must match.</p>
        </div>
        <label className="universe-picker">
          Screen within{" "}
          <select value={unavailable ? "" : universe} onChange={(e) => setUniverse(e.target.value as UniverseId)}>
            {unavailable && <option value="" hidden>Index unavailable</option>}
            {universes.map((u) => (
              <option key={u.id} value={u.id}>
                {u.label} ({u.count})
              </option>
            ))}
          </select>
        </label>
      </header>
      {showIndexNote && (
        <p className="muted">
          For index universes, add Nifty CSVs to your data folder or enable downloads in <Link to="/settings">Settings</Link>.
        </p>
      )}
      {universe === "watchlist" && currentUniverse?.count === 0 && (
        <p className="muted">Your watchlist is empty. Add stocks from the results or a stock page.</p>
      )}
      {error && <p role="alert" className="error-message">{error}</p>}

      <section className="screener-presets" aria-label="Preset screens">
        <div className="preset-chips">
          <span className="preset-label">Presets:</span>
          {presets.map((preset) => (
            <button
              key={preset.name}
              type="button"
              className={`chip ${activeScreenName === preset.name ? "active" : ""}`}
              title={preset.description}
              onClick={() => handleLoadPreset(preset)}
            >
              {preset.name}
            </button>
          ))}
        </div>
      </section>

      <section className="screener-saved-section" aria-label="Saved screens">
        <div className="saved-controls">
          {!isSaving ? (
            <button
              type="button"
              className="btn save-screen-btn"
              onClick={() => setIsSaving(true)}
            >
              Save screen
            </button>
          ) : (
            <form onSubmit={handleSaveScreen} className="save-form">
              <input
                type="text"
                placeholder="Screen name"
                aria-label="Screen name"
                maxLength={100}
                value={saveName}
                onChange={(e) => setSaveName(e.target.value)}
                autoFocus
              />
              <button type="submit" className="btn">
                Save
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setIsSaving(false);
                  setSaveName("");
                }}
              >
                Cancel
              </button>
            </form>
          )}

          {savedScreens.length > 0 && (
            <div className="saved-screens-list" aria-label="Your saved screens">
              <span className="saved-label">Saved screens:</span>
              <ul className="saved-chips">
                {savedScreens.map((s) => (
                  <li key={s.id} className="saved-chip-item">
                    {editingScreenId === s.id ? (
                      <span className="rename-inline-form">
                        <input
                          type="text"
                          aria-label={`Rename ${s.name}`}
                          maxLength={100}
                          value={renameValue}
                          onChange={(e) => setRenameValue(e.target.value)}
                          autoFocus
                        />
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => handleRenameScreen(s.id)}
                        >
                          OK
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => setEditingScreenId(null)}
                        >
                          Cancel
                        </button>
                      </span>
                    ) : (
                      <>
                        <button
                          type="button"
                          className={`chip ${activeScreenName === s.name ? "active" : ""}`}
                          onClick={() => handleLoadSavedScreen(s)}
                        >
                          {s.name}
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          aria-label={`Rename ${s.name}`}
                          title="Rename"
                          onClick={() => {
                            setEditingScreenId(s.id);
                            setRenameValue(s.name);
                          }}
                        >
                          ✎
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          aria-label={`Delete ${s.name}`}
                          title="Delete"
                          onClick={() => handleDeleteScreen(s.id, s.name)}
                        >
                          ✕
                        </button>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </section>

      <div className="screener-layout">
        <aside className="screener-picker tile tile-well" aria-label="Filter picker">
          {GROUPS.map((group) => (
            <div key={group.id}>
              <h2 className="tile-head">{group.label}</h2>
              <ul>
                {fields
                  .filter((f) => f.group === group.id)
                  .map((f) => (
                    <li key={f.id}>
                      <button
                        className="btn btn-ghost btn-sm picker-add"
                        type="button"
                        onClick={() => {
                          setActiveScreenName(null);
                          setDrafts((prev) => addDraft(prev, f));
                        }}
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
                    onChange={(e) => {
                      setActiveScreenName(null);
                      setDrafts((prev) => updateDraft(prev, d.id, { op: e.target.value as Op }));
                    }}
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
                      onChange={(e) => {
                        setActiveScreenName(null);
                        setDrafts((prev) => updateDraft(prev, d.id, { value: e.target.value }));
                      }}
                    />
                  )}
                  {d.op === "between" && (
                    <>
                      <span>and</span>
                      <input
                        type="number"
                        aria-label={`${field.label} upper value`}
                        value={d.valueTo}
                        onChange={(e) => {
                          setActiveScreenName(null);
                          setDrafts((prev) => updateDraft(prev, d.id, { valueTo: e.target.value }));
                        }}
                      />
                    </>
                  )}
                  {field.unit && <span className="muted">{field.unit}</span>}
                  <button
                    className="btn btn-ghost btn-sm"
                    type="button"
                    aria-label={`Remove ${field.label} filter`}
                    onClick={() => {
                      setActiveScreenName(null);
                      setDrafts((prev) => removeDraft(prev, d.id));
                    }}
                  >
                    Remove
                  </button>
                </li>
              );
            })}
          </ul>

          <p role="status" className="screener-count">
            {result ? <><strong>{plain(result.count)}</strong> {result.count === 1 ? "match" : "matches"}</> : "Running screen…"}
          </p>

          <BacktestPanel
            key={JSON.stringify([tested.universe, tested.conditions])}
            definition={tested}
            fields={fields}
            unfinished={drafts.length - tested.conditions.length}
          />

          {result && result.rows.length > 0 && (
            <div className="table-wrap">
              <table className="data-table" aria-label="Screener results">
                <thead>
                  <tr>
                    {columns.map(({ id, label }) => (
                      <th
                        key={id}
                        scope="col"
                        aria-sort={sort?.field === id ? (sort.ascending ? "ascending" : "descending") : undefined}
                      >
                        <button className="btn" type="button" onClick={() => setSort(nextSort(sort, id))}>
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
                          className="btn"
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
