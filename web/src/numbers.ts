// One place for every number the app shows: rupees, lakh and crore, percent, direction.
// Pages call these instead of building their own Intl formatters.

const plainFormat = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
const unitsFormat = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 3 });
const rupeeFormat = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const rupeeSignedFormat = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  signDisplay: "exceptZero",
});
const percentFormat = new Intl.NumberFormat("en-IN", {
  style: "percent",
  maximumFractionDigits: 2,
  signDisplay: "exceptZero",
});

export const LAKH = 1e5;
export const CRORE = 1e7;

export type Direction = "up" | "down" | "flat";

/** Plain number with Indian grouping: 12,34,567.5 */
export const plain = (value: number) => plainFormat.format(value);

/** Fund units, kept to 3 decimals as funds report them: 1.803 */
export const units = (value: number) => unitsFormat.format(value);

/** Rupees with Indian grouping: ₹3,842.10 */
export const rupee = (value: number) => rupeeFormat.format(value);

/** Signed rupee change: +₹12.40 or -₹3.10 (no sign at zero). */
export const rupeeChange = (value: number) => rupeeSignedFormat.format(value);

/** Rupees in lakh or crore for tight places: ₹4.82 Cr, ₹3.20 L. Under a lakh, the full figure. */
export function rupeeShort(value: number): string {
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= CRORE) return `${sign}₹${(abs / CRORE).toFixed(2)} Cr`;
  if (abs >= LAKH) return `${sign}₹${(abs / LAKH).toFixed(2)} L`;
  return rupee(value);
}

/** Share counts in lakh or crore: 12.40 L, 3.10 Cr. Under a lakh, plain grouping. */
export function countShort(value: number): string {
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= CRORE) return `${sign}${(abs / CRORE).toFixed(2)} Cr`;
  if (abs >= LAKH) return `${sign}${(abs / LAKH).toFixed(2)} L`;
  return plain(value);
}

/** A percent value (1.24 means 1.24%) with a sign: +1.24%, -0.50%, 0%. */
export const percentChange = (value: number) => percentFormat.format(value / 100);

/** A percent value without a sign: 62.5% */
export const percent = (value: number) => `${plainFormat.format(value)}%`;

/** Which way a change points. Null and zero are flat. */
export function direction(value: number | null | undefined): Direction {
  if (value == null || value === 0) return "flat";
  return value > 0 ? "up" : "down";
}

/** Marker that carries direction without colour. */
export const ARROW: Record<Direction, string> = { up: "▲", down: "▼", flat: "" };
