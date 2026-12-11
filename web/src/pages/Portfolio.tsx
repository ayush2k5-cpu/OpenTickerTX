import { useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router";
import { formatDay } from "../format";
import FundTable from "./FundTable";
import PortfolioInsights from "./PortfolioInsights";
import ZerodhaConnect from "./ZerodhaConnect";
import { percent, percentChange, plain, rupee, rupeeChange } from "../numbers";
import {
  addHolding,
  applyHoldingAdjustment,
  commitPortfolioImport,
  deleteHolding,
  deletePortfolio,
  editHolding,
  holdingAccount,
  holdingAmounts,
  importCommit,
  importFileError,
  loadPortfolio,
  previewPortfolioImport,
  type HoldingLine,
  type ImportPreview,
  type PortfolioData,
  type PortfolioRow,
} from "../portfolio";
import { Change, State, Tile } from "../ui";
import "./portfolio.css";

type Action = "add" | "add-fund" | "import" | "delete-all" | "zerodha" | number | `fund-${number}`;
export type Save = (action: Action, message: string, change: () => Promise<void>) => Promise<boolean>;
export type Feedback = { action: Action; message: string };

const money = (value: number | null) => value == null ? "—" : rupee(value);

function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="portfolio-facts">
      {items.map(([label, value]) => (
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  );
}

function Totals({ totals }: { totals: PortfolioData["totals"] }) {
  const change = (amount: number | null, pct: number | null) => (
    <>
      <Change value={amount} format={rupeeChange} />
      {pct != null && <small><Change value={pct} format={percentChange} /></small>}
    </>
  );
  const items = [
    { label: "Invested", value: money(totals.invested), tone: "deep" },
    { label: "Value now", value: money(totals.value), tone: "mid" },
    { label: "Gain", value: change(totals.gain, totals.gain_pct), tone: "ink" },
    { label: "Today’s change", value: change(totals.day_change, totals.day_change_pct), tone: "well" },
  ] as const;
  return (
    <section aria-label="Portfolio totals">
      <div className="portfolio-totals">
        {items.map(({ label, value, tone }) => (
          <Tile key={label} tone={tone}>
            <h2 className="tile-head">{label}</h2>
            <p>{value}</p>
          </Tile>
        ))}
      </div>
      {totals.unpriced > 0 && (
        <p className="muted">
          {totals.unpriced} {totals.unpriced === 1 ? "holding has" : "holdings have"} no price and {totals.unpriced === 1 ? "is" : "are"} left out of the totals.
        </p>
      )}
      {totals.funds_without_day_change > 0 && (
        <p className="muted">
          {totals.funds_without_day_change} {totals.funds_without_day_change === 1 ? "fund has" : "funds have"} no day change yet and count as no change today.
        </p>
      )}
    </section>
  );
}

function AccountField({ accountsId }: { accountsId: string }) {
  return (
    <label>
      Account
      <input type="text" name="account" list={accountsId} required />
    </label>
  );
}

function AmountFields({ line }: { line?: HoldingLine }) {
  return (
    <>
      <label>
        Quantity
        <input type="number" name="quantity" min="0" step="any" defaultValue={line?.quantity} required />
      </label>
      <label>
        Average price (₹)
        <input type="number" name="average_price" min="0" step="any" defaultValue={line?.average_price} required />
      </label>
    </>
  );
}

function readAmounts(form: FormData) {
  return holdingAmounts(String(form.get("quantity")), String(form.get("average_price")));
}

function AddHolding({ accountsId, disabled, error, save }: {
  accountsId: string;
  disabled: boolean;
  error?: string;
  save: Save;
}) {
  const [validation, setValidation] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    const account = holdingAccount(String(form.get("account")));
    const symbol = String(form.get("symbol")).trim().toUpperCase();
    const amounts = readAmounts(form);
    if (!account || !symbol || !amounts) {
      setValidation("Enter an account of 1–40 characters, an NSE symbol, and positive amounts.");
      return;
    }
    setValidation("");
    if (await save("add", `Added ${symbol}.`, () => addHolding({ account, symbol, ...amounts }))) {
      element.reset();
    }
  }

  return (
    <section className="portfolio-section" id="add-holding">
      <h2>Add a holding</h2>
      <form onSubmit={submit}>
        <fieldset className="portfolio-fields" disabled={disabled}>
          <AccountField accountsId={accountsId} />
          <label>
            NSE symbol
            <input type="text" name="symbol" required />
          </label>
          <AmountFields />
          <button className="btn" type="submit">Add holding</button>
        </fieldset>
      </form>
      {(validation || error) && <State kind="error">{validation || error}</State>}
    </section>
  );
}

const mappingFields = [
  { name: "symbol_column", label: "Symbol column" },
  { name: "quantity_column", label: "Quantity column" },
  { name: "average_column", label: "Average price column" },
] as const;

const changeLabels = { added: "Added", changed: "Changed", same: "Unchanged" } as const;

function Preview({ preview, account }: { preview: ImportPreview; account: string }) {
  return (
    <div className="portfolio-preview">
      <h3>Preview for {account}</h3>
      {preview.as_of && <p className="muted">Holdings as of {formatDay(preview.as_of)}</p>}
      {preview.lines.length > 0 ? (
        <div className="table-wrap" role="region" aria-label="Import preview" tabIndex={0}>
          <table className="data-table" aria-label="Holdings in the file">
            <thead>
              <tr>
                <th scope="col">Symbol</th>
                <th scope="col">Quantity</th>
                <th scope="col">Average price</th>
                <th scope="col">Change</th>
              </tr>
            </thead>
            <tbody>
              {preview.lines.map((line) => (
                <tr key={line.symbol}>
                  <th scope="row">{line.symbol}</th>
                  <td>{plain(line.quantity)}</td>
                  <td>{rupee(line.average_price)}</td>
                  <td>{changeLabels[line.change]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : !preview.funds?.length && (
        <State kind="empty">There are no holdings to import.</State>
      )}
      {preview.removed.length > 0 && (
        <section>
          <h4>Removed from {account}</h4>
          <ul>{preview.removed.map((symbol) => <li key={symbol}>{symbol}</li>)}</ul>
        </section>
      )}
      {preview.funds && preview.funds.length > 0 && (
        <div className="table-wrap" role="region" aria-label="Fund import preview" tabIndex={0}>
          <table className="data-table" aria-label="Mutual funds in the file">
            <thead>
              <tr>
                <th scope="col">Fund</th>
                <th scope="col">Units</th>
                <th scope="col">Average NAV</th>
                <th scope="col">Change</th>
              </tr>
            </thead>
            <tbody>
              {preview.funds.map((fund) => (
                <tr key={fund.isin}>
                  <th scope="row">{fund.name}</th>
                  <td>{plain(fund.quantity)}</td>
                  <td>{rupee(fund.average_price)}</td>
                  <td>{changeLabels[fund.change]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {preview.removed_funds.length > 0 && (
        <section>
          <h4>Funds removed from {account}</h4>
          <ul>{preview.removed_funds.map((name) => <li key={name}>{name}</li>)}</ul>
        </section>
      )}
      {preview.not_imported.length > 0 && (
        <section>
          <h4>Not imported</h4>
          <ul>
            {preview.not_imported.map(({ label, reason }, index) => (
              <li key={index}>{label} — {reason}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function ImportHoldings({ accountsId, portfolio, disabled, error, save }: {
  accountsId: string;
  portfolio: PortfolioData;
  disabled: boolean;
  error?: string;
  save: Save;
}) {
  const [columns, setColumns] = useState<string[] | null>(null);
  const [result, setResult] = useState<{
    preview: ImportPreview;
    account: string;
    portfolio: PortfolioData;
  } | null>(null);
  const [loading, setLoading] = useState(false);
  const [validation, setValidation] = useState("");
  const current = result?.portfolio === portfolio ? result : null;
  const payload = current && importCommit(current.account, current.preview);

  function clearPreview() {
    setResult(null);
    setValidation("");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    clearPreview();
    const form = new FormData(event.currentTarget);
    const account = holdingAccount(String(form.get("account")));
    const file = form.get("file");
    if (!account || !(file instanceof File) || !file.name) {
      setValidation("Enter an account of 1–40 characters and choose a file.");
      return;
    }
    const fileError = importFileError(file);
    if (fileError) {
      setValidation(fileError);
      return;
    }
    const mapping = columns ? {
      symbol_column: String(form.get("symbol_column")),
      quantity_column: String(form.get("quantity_column")),
      average_column: String(form.get("average_column")),
    } : undefined;
    setLoading(true);
    try {
      const preview = await previewPortfolioImport(file, account, mapping);
      if (preview.needs_mapping) setColumns(preview.columns);
      else setResult({ preview, account, portfolio });
    } catch (error) {
      setValidation((error as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="portfolio-section" id="import-holdings">
      <h2>Import holdings</h2>
      <p className="muted">Saving an import replaces all holdings in the chosen account.</p>
      <form onSubmit={submit} onChange={clearPreview}>
        <fieldset className="portfolio-fields" disabled={disabled || loading}>
          <AccountField accountsId={accountsId} />
          <label>
            CSV or XLSX file
            <input
              className="input"
              type="file"
              name="file"
              accept=".csv,.xlsx"
              required
              onChange={() => setColumns(null)}
            />
          </label>
          {columns && mappingFields.map(({ name, label }) => (
            <label key={name}>
              {label}
              <select name={name} required defaultValue="">
                <option value="" disabled>Choose a column</option>
                {columns.filter(Boolean).map((column, index) => (
                  <option key={index} value={column}>{column}</option>
                ))}
              </select>
            </label>
          ))}
          <button className="btn" type="submit">Preview import</button>
        </fieldset>
      </form>
      {columns && !current && !loading && !validation && (
        <p className="muted">Choose the three columns, then preview the import.</p>
      )}
      {loading && <State kind="loading">Reading file…</State>}
      {current && <Preview preview={current.preview} account={current.account} />}
      {(validation || (current && error)) && <State kind="error">{validation || error}</State>}
      {payload && (
        <button
          className="btn btn-primary"
          type="button"
          disabled={disabled || loading}
          onClick={async (event) => {
            const form = event.currentTarget.parentElement?.querySelector("form");
            if (await save("import", `Imported holdings for ${payload.account}.`, () => commitPortfolioImport(payload))) {
              form?.reset();
              setColumns(null);
              clearPreview();
            }
          }}
        >
          Save import
        </button>
      )}
    </section>
  );
}

function AccountLine({ line, symbol, disabled, error, save }: {
  line: HoldingLine;
  symbol: string;
  disabled: boolean;
  error?: string;
  save: Save;
}) {
  const [editing, setEditing] = useState(false);
  const [validation, setValidation] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const amounts = readAmounts(new FormData(event.currentTarget));
    if (!amounts) {
      setValidation("Enter a positive quantity and average price.");
      return;
    }
    setValidation("");
    if (await save(line.id, `Updated ${symbol} in ${line.account}.`, () => editHolding(line.id, amounts))) {
      setEditing(false);
    }
  }

  const adjustment = line.adjustment;
  return (
    <li className="portfolio-account">
      <h4>{line.account}</h4>
      {editing ? (
        <form onSubmit={submit}>
          <fieldset className="portfolio-fields" disabled={disabled}>
            <AmountFields line={line} />
            <button className="btn btn-primary" type="submit">Save changes</button>
            <button className="btn" type="button" onClick={() => { setEditing(false); setValidation(""); }}>
              Cancel
            </button>
          </fieldset>
        </form>
      ) : (
        <>
          <Facts items={[
            ["Quantity", plain(line.quantity)],
            ["Average price", rupee(line.average_price)],
            [line.live ? "Read on" : "Entered on", formatDay(line.entered_on)],
          ]} />
          {!line.live && <div className="portfolio-actions">
            <button className="btn" type="button" disabled={disabled} onClick={() => setEditing(true)}>Edit</button>
            <button
              className="btn"
              type="button"
              disabled={disabled}
              onClick={() => void save(line.id, `Deleted ${symbol} from ${line.account}.`, () => deleteHolding(line.id))}
            >
              Delete
            </button>
          </div>}
        </>
      )}
      {adjustment && (
        <div className="portfolio-adjustment">
          <p>
            Split or bonus adjustment available. The adjusted quantity is {plain(adjustment.new_quantity)}
            {" "}and the adjusted average price is {rupee(adjustment.new_average_price)}.
          </p>
          <button
            className="btn"
            type="button"
            disabled={disabled || editing}
            onClick={() => void save(line.id, `Applied adjustment for ${symbol}.`, () => applyHoldingAdjustment(line.id))}
          >
            Apply adjustment
          </button>
        </div>
      )}
      {(validation || error) && <State kind="error">{validation || error}</State>}
    </li>
  );
}

function Holding({ row, disabled, feedback, save }: {
  row: PortfolioRow;
  disabled: boolean;
  feedback: Feedback | null;
  save: Save;
}) {
  return (
    <li className="portfolio-holding">
      <div className="portfolio-stock">
        <div>
          <h3><Link to={`/stock/${encodeURIComponent(row.symbol)}`}>{row.symbol}</Link></h3>
          {row.name && row.name !== row.symbol && <p className="muted">{row.name}</p>}
        </div>
        <Facts items={[
          ["Quantity", plain(row.quantity)],
          ["Average price", rupee(row.average_price)],
          ["Value", money(row.value)],
          ["Gain", <Change value={row.gain} format={rupeeChange} />],
          ["Portfolio share", row.share_pct == null ? "—" : percent(row.share_pct)],
          ["Score", row.score == null ? "—" : row.score.toFixed(1)],
        ]} />
      </div>
      <details>
        <summary>{row.lines.length} {row.lines.length === 1 ? "account" : "accounts"}</summary>
        <ul className="portfolio-accounts">
          {row.lines.map((line) => (
            <AccountLine
              key={line.live ? line.account : line.id}
              line={line}
              symbol={row.symbol}
              disabled={disabled}
              error={feedback?.action === line.id ? feedback.message : undefined}
              save={save}
            />
          ))}
        </ul>
      </details>
    </li>
  );
}

export default function Portfolio() {
  const accountsId = useId();
  const [portfolio, setPortfolio] = useState<PortfolioData | null>(null);
  const [loadError, setLoadError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    loadPortfolio(controller.signal).then((data) => {
      if (!controller.signal.aborted) setPortfolio(data);
    }).catch(() => {
      if (!controller.signal.aborted) setLoadError("Could not load portfolio.");
    });
    return () => controller.abort();
  }, [attempt]);

  const save: Save = async (action, message, change) => {
    setFeedback(null);
    setNotice("");
    setSaving(true);
    try {
      await change();
      setNotice(message);
      try {
        setPortfolio(await loadPortfolio());
      } catch {
        setPortfolio(null);
        setLoadError("Changes were saved, but the portfolio could not be reloaded.");
      }
      return true;
    } catch (error) {
      setFeedback({ action, message: (error as Error).message });
      return false;
    } finally {
      setSaving(false);
    }
  };

  function clearAll() {
    if (window.confirm("Delete all holdings in every account?")) {
      void save("delete-all", "Deleted all holdings.", deletePortfolio);
    }
  }

  return (
    <section className="portfolio-page">
      <header className="page-head">
        <h1>Portfolio</h1>
        <p className="muted">Holdings stay in your local data file.</p>
        {portfolio && (
          <div className="portfolio-actions">
            <a href="#add-holding">Add a holding</a>
            <a href="#import-holdings">Import holdings</a>
          </div>
        )}
      </header>
      {portfolio && <ZerodhaConnect state={portfolio.zerodha} disabled={saving} save={save} />}
      {feedback?.action === "zerodha" && <State kind="error">{feedback.message}</State>}
      {loadError && (
        <div>
          <State kind="error">{loadError}</State>
          <button className="btn" type="button" onClick={() => { setLoadError(""); setAttempt(attempt + 1); }}>
            Retry
          </button>
        </div>
      )}
      {!portfolio && !loadError && <State kind="loading">Loading portfolio…</State>}
      {saving ? <State kind="loading">Saving changes…</State> : notice && <p role="status">{notice}</p>}
      {portfolio && (
        <>
          <Totals totals={portfolio.totals} />
          <PortfolioInsights insights={portfolio.insights} />
          <section className="portfolio-section">
            <div className="portfolio-actions">
              <h2>Holdings</h2>
              {(portfolio.rows.length > 0 || portfolio.funds.length > 0) && (
                <button className="btn" type="button" disabled={saving} onClick={clearAll}>Delete all</button>
              )}
            </div>
            {feedback?.action === "delete-all" && <State kind="error">{feedback.message}</State>}
            {portfolio.rows.length === 0 ? (
              <State kind="empty">Add a holding by entering its account and NSE symbol below, or import a CSV or XLSX file.</State>
            ) : (
              <ul className="portfolio-holdings">
                {portfolio.rows.map((row) => (
                  <Holding key={row.symbol} row={row} disabled={saving} feedback={feedback} save={save} />
                ))}
              </ul>
            )}
          </section>
          <FundTable
            funds={portfolio.funds}
            accountsId={accountsId}
            disabled={saving}
            feedback={feedback}
            save={save}
          />
          <datalist id={accountsId}>
            {portfolio.accounts.map((account) => <option key={account} value={account} />)}
          </datalist>
          <AddHolding
            accountsId={accountsId}
            disabled={saving}
            error={feedback?.action === "add" ? feedback.message : undefined}
            save={save}
          />
          <ImportHoldings
            accountsId={accountsId}
            portfolio={portfolio}
            disabled={saving}
            error={feedback?.action === "import" ? feedback.message : undefined}
            save={save}
          />
        </>
      )}
    </section>
  );
}
