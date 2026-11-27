import { describe, expect, it } from "vitest";
import {
  CHECK_TEXT,
  entryWhy,
  failedChecks,
  healthLine,
  peerLine,
  pillarWhy,
  rankedWhy,
  scoreWord,
  type RankedInput,
  type RedFlags,
  type Scorecard,
} from "./scorecard";

const pe: RankedInput = {
  id: "pe",
  value: 15,
  median: 20,
  rank: 0.75,
  better_than: 3,
  compared: 4,
  lower_is_better: true,
};

describe("rankedWhy", () => {
  it("names the value, the peer median and peers beaten", () => {
    expect(rankedWhy(pe)).toBe("P/E 15×, peer median 20×: cheaper than 3 of 4 peers.");
  });

  it("flips to the weak side when most peers do better", () => {
    expect(rankedWhy({ ...pe, value: 25, better_than: 1 })).toBe(
      "P/E 25×, peer median 20×: pricier than 3 of 4 peers.",
    );
  });

  it("shows fractions as percent", () => {
    const roe = { ...pe, id: "roe", value: 0.2, median: 0.15, lower_is_better: false };
    expect(rankedWhy(roe)).toBe("ROE 20%, peer median 15%: earns more than 3 of 4 peers.");
  });

  it("says when an input is missing", () => {
    expect(rankedWhy({ ...pe, id: "ev_ebitda", value: null, better_than: null })).toBe(
      "EV/EBITDA: not available, so it does not count.",
    );
  });
});

describe("entry point and red flags", () => {
  it("reads RSI, distance from high and trend", () => {
    expect(entryWhy({ id: "rsi_14", value: 70, subscore: 5 })).toBe("RSI 70: running hot after a strong run.");
    expect(entryWhy({ id: "dist_high_52w_pct", value: -12, subscore: 6 })).toContain("a pullback");
    expect(entryWhy({ id: "price_vs_sma_200_pct", value: -8, subscore: 6 })).toContain("below its 200-day");
    expect(entryWhy({ id: "rsi_14", value: null, subscore: null })).toBeNull();
  });

  const flags: RedFlags = {
    healthy: 5,
    checked: 7,
    total: 9,
    score: 7.1,
    checks: [
      { id: "leverage_down", status: "fail" },
      { id: "no_new_shares", status: "fail" },
      { id: "current_ratio_up", status: "not_checked" },
    ],
  };

  it("counts checks honestly", () => {
    expect(healthLine(flags)).toBe("5 of 7 checked healthy");
    expect(healthLine({ ...flags, checked: 9 })).toBe("5 of 9 healthy");
    expect(failedChecks(flags)).toEqual(["Debt load went up", "New shares issued (your slice got smaller)"]);
  });

  it("names the peer group", () => {
    const card: Scorecard = { overall: 6, peer: { level: "all", name: "All covered stocks", count: 6 }, pillars: [] };
    expect(peerLine(card)).toBe("Ranked against all 6 covered stocks (industry group too small).");
  });

  it("gives a word for each score band", () => {
    expect([9.2, 6.3, 4.6, 0.4, null].map(scoreWord)).toEqual(["Elite", "Strong", "Mixed", "Weak", "Not enough data"]);
  });
});

describe("wording rules", () => {
  const banned = /\b(buy|sell|target|recommend|must own|guaranteed)\b/i;

  it("never gives buy, sell or target wording", () => {
    const sentences = [
      ...["return_1y", "pe", "dividend_yield", "revenue_cagr_3y", "roe", "net_margin"].flatMap((id) => [
        rankedWhy({ ...pe, id }),
        rankedWhy({ ...pe, id, better_than: 0 }),
      ]),
      ...[20, 50, 80].map((v) => entryWhy({ id: "rsi_14", value: v, subscore: 0 })),
      ...[-2, -15, -40].map((v) => entryWhy({ id: "dist_high_52w_pct", value: v, subscore: 0 })),
      ...[-15, 5, 25].map((v) => entryWhy({ id: "price_vs_sma_200_pct", value: v, subscore: 0 })),
      ...Object.values(CHECK_TEXT).flatMap((t) => [t.pass, t.fail]),
      ...pillarWhy({ id: "valuation", score: 7, inputs: [pe] }),
    ];
    for (const s of sentences) expect(s).not.toMatch(banned);
  });
});
