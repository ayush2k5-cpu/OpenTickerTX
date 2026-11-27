import { useEffect, useRef } from "react";
import { CandlestickSeries, createChart, HistogramSeries, LineSeries } from "lightweight-charts";
import { token, useTheme } from "../design/theme";

export type Bar = {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  prev_close: number | null;
  volume: number | null;
};

export default function StockChart({ bars, candles }: { bars: Bar[]; candles: boolean }) {
  const container = useRef<HTMLDivElement>(null);
  const theme = useTheme();

  useEffect(() => {
    if (!container.current) return;
    const up = token("c-up");
    const down = token("c-down");
    const border = token("c-border");
    const chart = createChart(container.current, {
      autoSize: true,
      layout: {
        background: { color: token("c-bg") },
        textColor: token("c-text-muted"),
        fontFamily: token("font-sans"),
        attributionLogo: true,
      },
      grid: { vertLines: { color: border }, horzLines: { color: border } },
      rightPriceScale: { borderColor: border },
      timeScale: { borderColor: border },
    });

    if (candles) {
      const price = chart.addSeries(CandlestickSeries, {
        upColor: up,
        wickUpColor: up,
        downColor: down,
        wickDownColor: down,
        borderVisible: false,
      });
      price.setData(
        bars.map(({ date: time, open, high, low, close }) => {
          if (open == null || high == null || low == null || close == null) return { time };
          return { time, open, high, low, close };
        }),
      );
    } else {
      const price = chart.addSeries(LineSeries, { color: token("c-accent"), lineWidth: 2 });
      price.setData(
        bars.map(({ date: time, close }) => (close == null ? { time } : { time, value: close })),
      );
    }

    const volume = chart.addSeries(
      HistogramSeries,
      { priceFormat: { type: "volume" }, priceLineVisible: false, color: token("c-text-muted"), title: "Volume" },
      1,
    );
    volume.setData(
      bars.map(({ date: time, volume }) => (volume == null ? { time } : { time, value: volume })),
    );
    const [pricePane, volumePane] = chart.panes();
    pricePane.setStretchFactor(0.75);
    volumePane.setStretchFactor(0.25);
    chart.timeScale().fitContent();

    return () => chart.remove();
  }, [bars, candles, theme]);

  return <div className="stock-chart" ref={container} aria-label="Daily stock prices and volume" />;
}
