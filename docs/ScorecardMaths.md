# Scorecard Maths

The exact rules for fundamentals fields, the six-pillar scorecard, Piotroski red flags and the forecast. Otx22 and Otx25 build from this note; a build that disagrees with this note is wrong. Written 2026-11-28 (Otx20), after the `yfinance` spike.

All ratios are fractions (0.15 means 15 percent). "Year 0" is the latest annual period, "year 1" the one before, "year 3" three years before. Only annual periods are used. Any division by zero, by a missing value, or with a missing input gives null.

## 1. Fundamentals fields (`fundamentals_latest`)

From the snapshot:

| Field | Rule |
|---|---|
| `market_cap` | snapshot market cap (INR) |
| `pe` | snapshot trailing P/E. A P/E of zero or below is stored as null |
| `pb` | snapshot P/B |
| `ev_ebitda` | snapshot EV/EBITDA (null for lenders) |
| `dividend_yield` | snapshot dividend yield as a fraction (the adapter divides Yahoo's percent by 100) |

From the annual statements:

| Field | Rule |
|---|---|
| `revenue_growth_1y` | revenue0 / revenue1 - 1, only when revenue1 > 0 |
| `revenue_cagr_3y` | (revenue0 / revenue3) ^ (1/3) - 1, only when both > 0 |
| `eps_growth_1y` | eps0 / eps1 - 1, only when eps1 > 0 |
| `eps_cagr_3y` | (eps0 / eps3) ^ (1/3) - 1, only when both > 0 |
| `net_profit_growth_1y` | net_income0 / net_income1 - 1, only when net_income1 > 0 |
| `roe` | net_income0 / equity0, only when equity0 > 0 |
| `roce` | ebit0 / (total_assets0 - current_liabilities0), only when the denominator > 0 (null for lenders) |
| `net_margin` | net_income0 / revenue0 |
| `operating_margin` | operating_income0 / revenue0 (null for lenders) |
| `debt_to_equity` | total_debt0 / equity0, only when equity0 > 0 |

Statement values can be in another currency than the price (Infosys reports in USD). Every field above is either from the snapshot or a ratio within the statements, so no field mixes currencies. Never divide a snapshot value by a statement value.

## 2. Peer group

1. Covered stocks are stocks with a snapshot in the store.
2. The peer group is the covered stocks with the same NSE Industry (`instruments.sector`).
3. If that group has fewer than 5 covered stocks, use the covered stocks with the same `yfinance` sector.
4. If that group also has fewer than 5, use all covered stocks.
5. The response names the level used (`industry`, `sector` or `all`), the group name and the peer count (the group size, the stock included).

## 3. Percentile rank

For one input, take the non-null values of that input in the peer group. When the stock's own value is null, or fewer than 2 values exist, the input is missing.

    rank = (count of values below x + (count of values equal to x, minus 1) / 2) / (n - 1)

Here n is the number of non-null values. The rank runs from 0 (worst) to 1 (best). For inputs where lower is better, use 1 - rank.

Round every input value to 6 decimals before comparing, so values equal on paper tie in floating point too (172.8 / 1152 and 150 / 1000 are both 0.15).

## 4. Pillars

| Pillar | Inputs (direction) | Minimum inputs |
|---|---|---|
| Performance | `return_1y` (higher), `return_3m` (higher) | 1 of 2 |
| Valuation | `pe` (lower), `pb` (lower), `ev_ebitda` (lower), `dividend_yield` (higher) | 2 of 4 |
| Growth | `revenue_cagr_3y`, `eps_cagr_3y`, `net_profit_growth_1y` (all higher) | 2 of 3 |
| Profitability | `roe`, `roce`, `net_margin` (all higher) | 2 of 3 |
| Entry point | own rules (below), not peer ranks | 2 of 3 |
| Red flags | Piotroski (below) | 6 checks done |

A ranked pillar = mean of its available input ranks × 10. Under the minimum, the pillar is "not enough data" (null).

### Entry point

Three sub-scores from `metrics_latest`, each clamped to 0 to 10. The pillar is their mean. It is null when fewer than 2 sub-scores exist.

- RSI (`rsi_14`): d = |RSI - 50|. If d ≤ 10, the score is 10. Otherwise the score is 10 - (d - 10) / 2, so RSI 20 or 80 scores 0.
- Distance from the 52-week high (`dist_high_52w_pct`, in percent, 0 or below): a = |value|. If a ≤ 20, the score is a / 2, so the high itself scores 0 and 20 percent below scores 10. Otherwise the score is 10 - (a - 20) / 3, so 50 percent below scores 0.
- Price vs the 200-day average (`price_vs_sma_200_pct`, in percent): v from 0 to 10 scores 10. Below 0, the score is 10 + v / 2, so -20 scores 0. Above 10, the score is 10 - (v - 10) / 2, so +30 scores 0.

### Red flags (Piotroski)

Each check compares year 0 with year 1. A check with any input missing is "not checked". A check is never counted as failed for missing data.

| Check | Healthy when |
|---|---|
| `positive_net_income` | net_income0 > 0 |
| `positive_operating_cash_flow` | operating_cash_flow0 > 0 |
| `roa_up` | net_income0 / total_assets0 > net_income1 / total_assets1 |
| `cash_flow_above_profit` | operating_cash_flow0 > net_income0 |
| `leverage_down` | total_debt0 / total_assets0 < total_debt1 / total_assets1 |
| `current_ratio_up` | current_assets0 / current_liabilities0 > the same for year 1 |
| `no_new_shares` | shares0 ≤ shares1 |
| `gross_margin_up` | gross_profit0 / revenue0 > the same for year 1 |
| `asset_turnover_up` | revenue0 / total_assets0 > the same for year 1 |

`leverage_down` uses total debt, because long-term debt is missing for many companies (spike). Lenders cannot run `current_ratio_up` or `gross_margin_up`, so they get 7 checks.

- Healthy count = checks that pass.
- Checks done = pass plus fail.
- Red flags pillar = healthy / done × 10. It is null when fewer than 6 checks are done.
- The UI shows "x of 9 healthy", or "x of 7 checked healthy" when fewer checks were done.

## 5. Overall score

Mean of the available pillars, from the unrounded pillar values, then rounded to 1 decimal. It is null when fewer than 4 pillars exist. Pillar scores are stored and shown rounded to 1 decimal. All rounding is half up (6.25 becomes 6.3), not Python's default `round`, which gives 6.2.

## 6. Recompute

Scores recompute for all covered stocks after every fundamentals refresh and after every daily price update. Performance and entry point read `metrics_latest`.

## 7. Forecast (Otx25, stretch)

1. For revenue and for EPS separately, take the last 4 or 5 annual values, oldest first, as t = 0, 1, 2, ...
2. No forecast when there are fewer than 4 values or any value is 0 or below. Reasons: `too_few_years`, `non_positive`.
3. Fit ln(value) = a + b·t by least squares and compute R² on the log values. No forecast when R² < 0.6. Reason: `poor_fit`.
4. Project t_last + 1 and t_last + 2 as exp(a + b·t). Implied yearly growth = exp(b) - 1.
5. Always label it "Model estimate, not analyst view".

## 8. Worked example (test fixture)

Fixture files:
- `tests/fixtures/scorecard/fundamentals.json` is for the fake fundamentals source. It covers 6 stocks plus `FAILCO`, which always raises.
- `tests/fixtures/scorecard/seed.json` holds the `instruments.sector` (NSE Industry) and `metrics_latest` values.

Five stocks share NSE Industry "Widgets", so they rank among themselves. LENDCO is a lender with NSE Industry "Banks" (alone) and `yfinance` sector "Financial Services" (alone), so it falls back to all 6 covered stocks.

### Inputs (Widgets)

| Stock | P/E | P/B | EV/EBITDA | Div yield | 1y return | 3m return | Revenue CAGR 3y | EPS CAGR 3y | NP growth 1y | ROE | ROCE | Net margin |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ALFA | 10 | 1 | 6 | 0.04 | 40 | 10 | 0.10 | 0.10 | 0.10 | 0.20 | 0.2349 | 0.20 |
| BRAVO | 15 | 2 | 8 | 0.03 | 30 | 5 | 0.20 | 0.20 | 0.20 | 0.15 | 0.1728 | 0.10 |
| CHARLIE | 20 | 3 | 10 | 0.02 | 20 | 0 | 0.00 | 0.00 | 0.00 | 0.15 | 0.1250 | 0.15 |
| DELTA | 25 | 4 | 12 | 0.01 | 10 | -5 | 0.30 | 0.2593 | 0.30 | 0.1098 | 0.1172 | 0.05 |
| ECHO | 30 | 5 | null | 0.00 | 0 | -10 | -0.10 | -0.1531 | -0.10 | 0.02 | 0.0156 | 0.02 |

Ranks to check by hand:
- With 5 distinct values, ranks are 0, 0.25, 0.5, 0.75 and 1.
- EV/EBITDA has 4 values (ECHO is null), so its ranks are 0, 1/3, 2/3 and 1.
- BRAVO and CHARLIE tie on ROE (0.15). 2 values are below and 1 other is equal, so each gets (2 + 0.5) / 4 = 0.625.

### Expected results

| Stock | Performance | Valuation | Growth | Profitability | Entry point | Red flags | Overall | Piotroski |
|---|---|---|---|---|---|---|---|---|
| ALFA | 10.0 | 10.0 | 5.0 | 10.0 | 10.0 | 10.0 | 9.2 | 9 of 9 |
| BRAVO | 7.5 | 7.3 | 7.5 | 6.3 | 2.8 | 6.7 | 6.3 | 6 of 9 |
| CHARLIE | 5.0 | 4.6 | 2.5 | 6.3 | 8.3 | 3.3 | 5.0 | 3 of 9 |
| DELTA | 2.5 | 1.9 | 10.0 | 2.5 | 5.0 | 5.6 | 4.6 | 5 of 9 |
| ECHO | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 2.2 | 0.4 | 2 of 9 |
| LENDCO (all covered) | 5.0 | 6.7 | 6.0 | 6.5 | 7.5 | 10.0 | 6.9 | 7 of 7 checked |

Failed checks:
- BRAVO fails `leverage_down`, `current_ratio_up` and `gross_margin_up`.
- CHARLIE passes only `positive_net_income`, `positive_operating_cash_flow` and `no_new_shares`.
- DELTA fails `leverage_down`, `current_ratio_up`, `no_new_shares` and `gross_margin_up`.

Worked by hand:
- ALFA valuation: best on all 4 inputs, so (1 + 1 + 1 + 1) / 4 × 10 = 10.0. Growth: middle on all 3, so 0.5 × 10 = 5.0. Overall: (10 + 10 + 5 + 10 + 10 + 10) / 6 = 9.17, which rounds to 9.2.
- BRAVO valuation: P/E 0.75, P/B 0.75, EV/EBITDA 2/3, dividend yield 0.75. Mean 0.729 × 10 = 7.3.
- BRAVO profitability: ROE 0.625, ROCE 0.75, net margin 0.5. Mean 0.625 × 10 = 6.25, which rounds half up to 6.3.
- BRAVO entry point: RSI 70 gives d = 20 and 10 - 5 = 5.0. 2 percent below the high gives 1.0. 25 percent above the 200-day average gives 10 - 7.5 = 2.5. Mean 2.83, which rounds to 2.8.
- BRAVO overall: (7.5 + 7.292 + 7.5 + 6.25 + 2.833 + 6.667) / 6 = 6.34, which rounds to 6.3.
- ECHO red flags: only `positive_net_income` and `positive_operating_cash_flow` pass, so 2 of 9 and 2.2.
- LENDCO: ranked among all 6. It has no EV/EBITDA and no ROCE. Its net margin (0.20) ties ALFA, so (4 + 0.5) / 5 = 0.9. Its ROE (0.125) has 2 values below, so 0.4. Profitability: (0.4 + 0.9) / 2 × 10 = 6.5.
- LENDCO red flags: `current_ratio_up` and `gross_margin_up` are not checked. The other 7 pass, so 10.0 and "7 of 7 checked healthy".

The numbers above come from a reference calculation of this note and were spot-checked by hand. If a build disagrees, recheck the build against the rules first, then this table.
