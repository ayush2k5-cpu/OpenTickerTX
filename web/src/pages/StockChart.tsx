import { useEffect, useRef } from "react";
import { CandlestickSeries, createChart, HistogramSeries, LineSeries } from "lightweight-charts";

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

  useEffect(() => {
    if (!container.current) return;
    const chart = createChart(container.current, {
      autoSize: true,
      layout: {
        background: { color: "#141826" },
        textColor: "#a8b0c6",
        attributionLogo: true,
      },
      grid: { vertLines: { color: "#252b3f" }, horzLines: { color: "#252b3f" } },
      rightPriceScale: { borderColor: "#252b3f" },
      timeScale: { borderColor: "#252b3f" },
    });

    if (candles) {
      const price = chart.addSeries(CandlestickSeries, {
        upColor: "#7cf5c2",
        wickUpColor: "#7cf5c2",
        downColor: "#ff929c",
        wickDownColor: "#ff929c",
        borderVisible: false,
      });
      price.setData(
        bars.map(({ date: time, open, high, low, close }) => {
          if (open == null || high == null || low == null || close == null) return { time };
          return { time, open, high, low, close };
        }),
      );
    } else {
      const price = chart.addSeries(LineSeries, { color: "#7cf5c2", lineWidth: 2 });
      price.setData(
        bars.map(({ date: time, close }) => (close == null ? { time } : { time, value: close })),
      );
    }

    const volume = chart.addSeries(
      HistogramSeries,
      { priceFormat: { type: "volume" }, priceLineVisible: false, color: "#7186c1", title: "Volume" },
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
  }, [bars, candles]);

  return <div className="stock-chart" ref={container} aria-label="Daily stock prices and volume" />;
}
