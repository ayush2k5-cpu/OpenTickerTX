// Scorecard wording: pillar labels, the plain-English "why" sentences and red-flag text.
// The API sends numbers only; every sentence the user reads is built here from templates,
// so the tone can change without a backend change. Signals only: never buy, sell or targets.
import { percent, plain } from "./numbers";

export type PillarId =
  | "performance"
  | "valuation"
  | "growth"
  | "profitability"
  | "entry_point"
  | "red_flags";

export type RankedInput = {
  id: string;
  value: number | null;
  median: number | null;
  rank: number | null;
  better_than: number | null;
  compared: number;
  lower_is_better: boolean;
};
export type EntryInput = { id: string; value: number | null; subscore: number | null };
export type Pillar = { id: PillarId; score: number | null; inputs?: (RankedInput | EntryInput)[] };
export type Scorecard = {
  overall: number | null;
  peer: { level: "industry" | "sector" | "all"; name: string; count: number };
  pillars: Pillar[];
};
export type CheckStatus = "pass" | "fail" | "not_checked";
export type RedFlags = {
  healthy: number;
  checked: number;
  total: number;
  score: number | null;
  checks: { id: string; status: CheckStatus }[];
};

export const PILLAR_LABELS: Record<PillarId, string> = {
  performance: "Performance",
  valuation: "Valuation",
  growth: "Growth",
  profitability: "Profitability",
  entry_point: "Entry point",
  red_flags: "Red flags",
};

// Inputs as fractions (fundamentals) or percent numbers (price metrics).
const share = (v: number) => percent(Math.round(v * 1000) / 10);
const pct = (v: number) => percent(Math.round(v * 10) / 10);
const times = (v: number) => `${plain(Math.round(v * 10) / 10)}×`;

const INPUTS: Record<string, { label: string; format: (v: number) => string; good: string; bad: string }> = {
  return_1y: { label: "1-year return", format: pct, good: "ran harder than", bad: "lagged" },
  return_3m: { label: "3-month return", format: pct, good: "ran harder than", bad: "lagged" },
  pe: { label: "P/E", format: times, good: "cheaper than", bad: "pricier than" },
  pb: { label: "P/B", format: times, good: "cheaper than", bad: "pricier than" },
  ev_ebitda: { label: "EV/EBITDA", format: times, good: "cheaper than", bad: "pricier than" },
  dividend_yield: { label: "Dividend yield", format: share, good: "pays more than", bad: "pays less than" },
  revenue_cagr_3y: { label: "Revenue growth (3y, a year)", format: share, good: "grew faster than", bad: "grew slower than" },
  eps_cagr_3y: { label: "EPS growth (3y, a year)", format: share, good: "grew faster than", bad: "grew slower than" },
  net_profit_growth_1y: { label: "Profit growth (1y)", format: share, good: "grew faster than", bad: "grew slower than" },
  roe: { label: "ROE", format: share, good: "earns more than", bad: "earns less than" },
  roce: { label: "ROCE", format: share, good: "earns more than", bad: "earns less than" },
  net_margin: { label: "Net margin", format: share, good: "keeps more than", bad: "keeps less than" },
};

/** "P/E 15×, peer median 20×: cheaper than 3 of 4 peers." */
export function rankedWhy(input: RankedInput): string {
  const meta = INPUTS[input.id] ?? { label: input.id, format: plain, good: "ahead of", bad: "behind" };
  if (input.value == null) return `${meta.label}: not available, so it does not count.`;
  const head = `${meta.label} ${meta.format(input.value)}`;
  const median = input.median == null ? "" : `, peer median ${meta.format(input.median)}`;
  if (input.better_than == null || input.compared < 1) return `${head}${median}.`;
  const beaten = input.better_than;
  const verb = beaten * 2 >= input.compared ? meta.good : meta.bad;
  const count = verb === meta.good ? beaten : input.compared - beaten;
  return `${head}${median}: ${verb} ${count} of ${input.compared} peers.`;
}

const ENTRY: Record<string, (v: number) => string> = {
  rsi_14: (v) =>
    v >= 40 && v <= 60
      ? `RSI ${plain(Math.round(v))}: calm, not stretched either way.`
      : v > 60
        ? `RSI ${plain(Math.round(v))}: running hot after a strong run.`
        : `RSI ${plain(Math.round(v))}: beaten down lately.`,
  dist_high_52w_pct: (v) =>
    v > -5
      ? `${pct(Math.abs(v))} below its 52-week high: right at the top.`
      : v >= -20
        ? `${pct(Math.abs(v))} below its 52-week high: a pullback, not a crash.`
        : `${pct(Math.abs(v))} below its 52-week high: a deep drop.`,
  price_vs_sma_200_pct: (v) =>
    v >= 0 && v <= 10
      ? `${pct(v)} above its 200-day average: a steady uptrend.`
      : v > 10
        ? `${pct(v)} above its 200-day average: stretched far above trend.`
        : `${pct(Math.abs(v))} below its 200-day average: under its long trend.`,
};

export function entryWhy(input: EntryInput): string | null {
  return input.value == null ? null : (ENTRY[input.id]?.(input.value) ?? null);
}

/** One sentence per input, for the tap-to-open "why" under a pillar. */
export function pillarWhy(pillar: Pillar): string[] {
  if (pillar.id === "red_flags") return [];
  const inputs = pillar.inputs ?? [];
  if (pillar.id === "entry_point") {
    return inputs.map((i) => entryWhy(i as EntryInput)).filter((s): s is string => s != null);
  }
  return inputs.map((i) => rankedWhy(i as RankedInput));
}

export function peerLine(card: Scorecard): string {
  const { level, name, count } = card.peer;
  if (level === "industry") return `Ranked against ${count} ${name} stocks.`;
  if (level === "sector") return `Ranked against ${count} ${name} stocks (industry group too small).`;
  return `Ranked against all ${count} covered stocks (industry group too small).`;
}

export const CHECK_TEXT: Record<string, { pass: string; fail: string }> = {
  positive_net_income: { pass: "Made a profit last year", fail: "Made a loss last year" },
  positive_operating_cash_flow: { pass: "Business brought in cash", fail: "Business burned cash" },
  roa_up: { pass: "Return on assets went up", fail: "Return on assets went down" },
  cash_flow_above_profit: { pass: "Cash flow beat reported profit", fail: "Cash flow trailed reported profit" },
  leverage_down: { pass: "Debt load went down", fail: "Debt load went up" },
  current_ratio_up: { pass: "Short-term cushion got thicker", fail: "Short-term cushion got thinner" },
  no_new_shares: { pass: "No new shares issued", fail: "New shares issued (your slice got smaller)" },
  gross_margin_up: { pass: "Gross margin went up", fail: "Gross margin went down" },
  asset_turnover_up: { pass: "Sales per rupee of assets went up", fail: "Sales per rupee of assets went down" },
};

/** "7 of 9 healthy", or "7 of 7 checked healthy" when some checks lack data. */
export function healthLine(flags: RedFlags): string {
  return flags.checked === flags.total
    ? `${flags.healthy} of ${flags.total} healthy`
    : `${flags.healthy} of ${flags.checked} checked healthy`;
}

export function failedChecks(flags: RedFlags): string[] {
  return flags.checks.filter((c) => c.status === "fail").map((c) => CHECK_TEXT[c.id]?.fail ?? c.id);
}

/** A one-word read of a 0-10 score, for the big numeral. */
export function scoreWord(score: number | null): string {
  if (score == null) return "Not enough data";
  if (score >= 8) return "Elite";
  if (score >= 6) return "Strong";
  if (score >= 4) return "Mixed";
  return "Weak";
}
