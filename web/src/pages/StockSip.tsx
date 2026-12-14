import { useState } from "react";
import { percentChange, rupee, rupeeChange } from "../numbers";
import { computeSip, defaultSipStart } from "../sip";
import type { Bar } from "./StockChart";

const longDate = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "UTC" });

export default function StockSip({ bars }: { bars: Bar[] }) {
  const [amount, setAmount] = useState("5000");
  const [start, setStart] = useState(() => defaultSipStart(bars));
  const result = computeSip(bars, Number(amount), start || defaultSipStart(bars));

  return (
    <section className="stock-sip" aria-labelledby="stock-sip-heading">
      <h2 id="stock-sip-heading" className="section-head">Monthly buying, looked back</h2>
      <div className="stock-sip-inputs">
        <label>
          Monthly amount (₹)
          <input className="search" type="number" min="1" step="500" inputMode="numeric" value={amount}
            onChange={(event) => setAmount(event.target.value)} />
        </label>
        <label>
          Start date
          <input className="search" type="date" value={start} min={bars[0]?.date} max={bars[bars.length - 1]?.date}
            onChange={(event) => setStart(event.target.value)} />
        </label>
      </div>
      {result ? (
        <>
          <dl className="stock-sip-result">
            <div><dt>Invested</dt><dd>{rupee(result.invested)}</dd></div>
            <div><dt>Value now</dt><dd>{rupee(result.value)}</dd></div>
            <div>
              <dt>Gain</dt>
              <dd>{rupeeChange(result.gain)} ({percentChange(result.gainPct)})</dd>
            </div>
          </dl>
          <p className="muted">
            {result.months} monthly buys from <time dateTime={result.start}>{longDate.format(new Date(result.start))}</time>
            .{result.startedLater && " Stored prices start after the date you chose."}
          </p>
        </>
      ) : (
        <p className="muted">Enter an amount and a start date inside the stored history.</p>
      )}
      <p className="muted">
        A look back, not a forecast. Buys at the close of each month's first trading day. No costs,
        taxes or dividends. Past results do not show what comes next.
      </p>
    </section>
  );
}
