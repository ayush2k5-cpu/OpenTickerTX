export type DisplayPrice = {
  label: "delayed" | "close";
  price: number | null;
  change: number | null;
  change_pct: number | null;
  quote_time: string | null;
};

const quoteTime = new Intl.DateTimeFormat("en-IN", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "Asia/Kolkata",
});

export function QuoteLabel({ quote }: { quote: DisplayPrice }) {
  const timestamp = quote.quote_time;
  return quote.label === "delayed" && timestamp ? (
    <>
      Delayed · <time dateTime={timestamp}>{quoteTime.format(new Date(timestamp))} IST</time>
    </>
  ) : "Close";
}
