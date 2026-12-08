import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { formatDay } from "../format";
import {
  addFund,
  deleteFund,
  editFund,
  watchFundSearch,
  type FundLine,
  type FundMatch,
  type FundRow,
  type SearchState,
} from "../funds";
import { percent, plain, rupee, rupeeChange } from "../numbers";
import { holdingAccount, holdingAmounts } from "../portfolio";
import { Change, State } from "../ui";
import type { Feedback, Save } from "./Portfolio";

type Props = {
  funds: FundRow[];
  accountsId: string;
  disabled: boolean;
  feedback: Feedback | null;
  save: Save;
};

const money = (value: number | null) => value == null ? "—" : rupee(value);

function FundAccountLine({ line, fund, disabled, error, save }: {
  line: FundLine;
  fund: FundRow;
  disabled: boolean;
  error?: string;
  save: Save;
}) {
  const [editing, setEditing] = useState(false);
  const [validation, setValidation] = useState("");
  const action = `fund-${line.id}` as const;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const amounts = holdingAmounts(String(form.get("quantity")), String(form.get("average_price")));
    if (!amounts) {
      setValidation("Enter positive units and average NAV.");
      return;
    }
    setValidation("");
    if (await save(action, `Updated ${fund.name} in ${line.account}.`, () => editFund(line.id, amounts))) {
      setEditing(false);
    }
  }

  return (
    <li className="portfolio-account">
      <h4>{line.account}</h4>
      {editing ? (
        <form onSubmit={submit}>
          <fieldset className="portfolio-fields" disabled={disabled}>
            <label>
              Units
              <input type="number" name="quantity" min="0" step="any" defaultValue={line.quantity} required />
            </label>
            <label>
              Average NAV (₹)
              <input type="number" name="average_price" min="0" step="any" defaultValue={line.average_price} required />
            </label>
            <button className="btn btn-primary" type="submit">Save changes</button>
            <button className="btn" type="button" onClick={() => { setEditing(false); setValidation(""); }}>
              Cancel
            </button>
          </fieldset>
        </form>
      ) : (
        <>
          <dl className="portfolio-facts">
            <div><dt>Units</dt><dd>{plain(line.quantity)}</dd></div>
            <div><dt>Average NAV</dt><dd>{rupee(line.average_price)}</dd></div>
            <div><dt>{line.live ? "Read on" : "Entered on"}</dt><dd>{formatDay(line.entered_on)}</dd></div>
          </dl>
          {!line.live && <div className="portfolio-actions">
            <button className="btn" type="button" disabled={disabled} onClick={() => setEditing(true)}>Edit</button>
            <button
              className="btn"
              type="button"
              disabled={disabled}
              onClick={() => void save(action, `Deleted ${fund.name} from ${line.account}.`, () => deleteFund(line.id))}
            >
              Delete
            </button>
          </div>}
        </>
      )}
      {(validation || error) && <State kind="error">{validation || error}</State>}
    </li>
  );
}

function Fund({ fund, disabled, feedback, save }: Omit<Props, "funds" | "accountsId"> & { fund: FundRow }) {
  const facts: [string, ReactNode][] = [
    ["Units", plain(fund.quantity)],
    ["Average NAV", rupee(fund.average_price)],
    ["Value", money(fund.value)],
    ["Gain", <Change value={fund.gain} format={rupeeChange} />],
    ["Today’s change", <Change value={fund.day_change} format={rupeeChange} />],
    ["Portfolio share", fund.share_pct == null ? "—" : percent(fund.share_pct)],
    [
      "NAV date",
      fund.nav_date == null ? "No NAV" : (
        <>{formatDay(fund.nav_date)}{fund.old && <> <small className="muted">old</small></>}</>
      ),
    ],
  ];
  return (
    <li className="portfolio-holding">
      <div className="portfolio-stock">
        <div>
          <h3>{fund.name}</h3>
          <p className="muted">{fund.isin}</p>
        </div>
        <dl className="portfolio-facts">
          {facts.map(([label, value]) => (
            <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
          ))}
        </dl>
      </div>
      <details>
        <summary>{fund.lines.length} {fund.lines.length === 1 ? "account" : "accounts"}</summary>
        <ul className="portfolio-accounts">
          {fund.lines.map((line) => (
            <FundAccountLine
              key={line.live ? line.account : line.id}
              line={line}
              fund={fund}
              disabled={disabled}
              error={feedback?.action === `fund-${line.id}` ? feedback.message : undefined}
              save={save}
            />
          ))}
        </ul>
      </details>
    </li>
  );
}

function AddFund({ accountsId, disabled, error, save }: {
  accountsId: string;
  disabled: boolean;
  error?: string;
  save: Save;
}) {
  const [text, setText] = useState("");
  const [search, setSearch] = useState<SearchState>({ kind: "idle" });
  const [picked, setPicked] = useState<FundMatch | null>(null);
  const [validation, setValidation] = useState("");

  useEffect(() => watchFundSearch(text, setSearch), [text]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    const account = holdingAccount(String(form.get("account")));
    const amounts = holdingAmounts(String(form.get("quantity")), String(form.get("average_price")));
    if (!picked || !account || !amounts) {
      setValidation("Pick a scheme, enter an account of 1–40 characters, and positive units and average NAV.");
      return;
    }
    setValidation("");
    if (await save("add-fund", `Added ${picked.name}.`, () => addFund({ account, isin: picked.isin, ...amounts }))) {
      element.reset();
      setText("");
      setPicked(null);
    }
  }

  return (
    <section className="portfolio-section" id="add-fund">
      <h2>Add a mutual fund</h2>
      <form onSubmit={submit}>
        <fieldset className="portfolio-fields" disabled={disabled}>
          <label>
            Fund name
            <input
              type="search"
              value={text}
              onChange={(event) => { setText(event.target.value); setPicked(null); }}
              placeholder="Type at least 3 characters"
            />
          </label>
          {picked && <p>Selected: {picked.name} ({picked.isin})</p>}
          <label>
            Account
            <input type="text" name="account" list={accountsId} required />
          </label>
          <label>
            Units
            <input type="number" name="quantity" min="0" step="any" required />
          </label>
          <label>
            Average NAV (₹)
            <input type="number" name="average_price" min="0" step="any" required />
          </label>
          <button className="btn" type="submit">Add fund</button>
        </fieldset>
      </form>
      {!picked && search.kind === "loading" && <State kind="loading">Searching funds…</State>}
      {!picked && search.kind === "error" && <State kind="error">{search.message}</State>}
      {!picked && search.kind === "done" && (
        search.matches.length === 0 ? (
          <State kind="empty">No fund matches this name.</State>
        ) : (
          <ul className="portfolio-accounts" aria-label="Matching schemes">
            {search.matches.map((match) => (
              <li key={match.isin}>
                <button className="btn" type="button" onClick={() => setPicked(match)}>
                  {match.name} — NAV {rupee(match.nav)} on {formatDay(match.nav_date)}
                </button>
              </li>
            ))}
          </ul>
        )
      )}
      {(validation || error) && <State kind="error">{validation || error}</State>}
    </section>
  );
}

export default function FundTable({ funds, accountsId, disabled, feedback, save }: Props) {
  return (
    <>
      <section className="portfolio-section">
        <h2>Mutual funds</h2>
        {funds.length === 0 ? (
          <State kind="empty">No mutual funds yet. Add one below or import a Zerodha file.</State>
        ) : (
          <ul className="portfolio-holdings">
            {funds.map((fund) => (
              <Fund key={fund.isin} fund={fund} disabled={disabled} feedback={feedback} save={save} />
            ))}
          </ul>
        )}
        <p className="muted">NAVs come from AMFI, for personal use.</p>
      </section>
      <AddFund
        accountsId={accountsId}
        disabled={disabled}
        error={feedback?.action === "add-fund" ? feedback.message : undefined}
        save={save}
      />
    </>
  );
}
