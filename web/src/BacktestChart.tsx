import { useEffect, useRef, useState } from "react";
import { createChart, LineSeries, LineStyle } from "lightweight-charts";
import { LINES, type BacktestResult, type LineKey } from "./backtest";
import { token, useTheme } from "./design/theme";
import { formatDay } from "./format";
import { plain } from "./numbers";

// The rule is the one coloured line; the two comparisons are neutral and differ by dash.
const STYLE: Record<LineKey, { colour: string; line: LineStyle; width: 2 | 3 }> = {
  screen: { colour: "c-accent", line: LineStyle.Solid, width: 3 },
  average: { colour: "c-text", line: LineStyle.Dashed, width: 2 },
  nifty50: { colour: "c-text-muted", line: LineStyle.Dotted, width: 2 },
};

export default function BacktestChart({ result }: { result: BacktestResult }) {
  const container = useRef<HTMLDivElement>(null);
  const theme = useTheme();
  const [hovered, setHovered] = useState<number | null>(null);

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
      // Five years is about 1,250 days: let them squeeze into a phone-width plot.
      timeScale: { borderColor: border, minBarSpacing: 0.05 },
      // The page must still scroll when a finger or wheel passes over the chart.
      handleScroll: false,
      handleScale: false,
    });
    for (const { key } of LINES) {
      const style = STYLE[key];
      chart
        .addSeries(LineSeries, {
          color: token(style.colour),
          lineStyle: style.line,
          lineWidth: style.width,
          priceLineVisible: false,
          lastValueVisible: false,
          priceFormat: { type: "price", precision: 0, minMove: 1 },
        })
        .setData(result.dates.map((time, i) => ({ time, value: result.series[key][i] })));
    }
    // The chart cannot be dragged, so the whole period must stay in view after any resize.
    chart.timeScale().subscribeSizeChange(() => chart.timeScale().fitContent());
    chart.timeScale().fitContent();
    const at = new Map(result.dates.map((date, i) => [date, i]));
    chart.subscribeCrosshairMove(({ time }) => setHovered(at.get(String(time)) ?? null));
    return () => chart.remove();
  }, [result, theme]);

  const i = hovered ?? result.dates.length - 1;

  return (
    <figure className="backtest-chart-figure">
      <figcaption>
        <p className="muted">What ₹100 was worth on {formatDay(result.dates[i])}</p>
        <ul className="backtest-legend">
          {LINES.map(({ key, label }) => (
            <li key={key}>
              <span aria-hidden="true" className={`backtest-swatch backtest-swatch-${key}`} />
              {label} <strong>₹{plain(Math.round(result.series[key][i]))}</strong>
            </li>
          ))}
        </ul>
      </figcaption>
      <div
        className="backtest-chart"
        ref={container}
        role="img"
        aria-label={`Line chart of ₹100 from ${formatDay(result.start)} to ${formatDay(result.end)} for your rule, the average stock and Nifty 50`}
      />
    </figure>
  );
}
