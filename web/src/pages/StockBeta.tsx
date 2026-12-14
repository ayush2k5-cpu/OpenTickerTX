export type Beta = { value: number; label: "Low" | "Medium" | "High" };

const multiple = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

export default function StockBeta({ beta }: { beta?: Beta | null }) {
  if (!beta) return null;

  return (
    <div>
      <p><strong>{beta.label} volatility</strong> · {multiple.format(beta.value)} times the Nifty 50 (beta)</p>
      <p>Based on how the stock moved with the index over the past 12 months.</p>
    </div>
  );
}
