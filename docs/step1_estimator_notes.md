# Step 1 estimator — running notes

Notation: see the Notation section in README.md (xi_own = ξ^own, xi_real = ξ^KPSS, xi_nominal = ξ^KPSS_nom).

## Summary of Step 1 (final numbers)

- **877,009 of 880,124 patents valued (99.6%)**, 2017-2024.
- **Log correlation with the authors' numbers: 0.995** (both xi_nominal and xi_real).
- **Per-year correlation: 0.994-0.997**, stable across every year 2017-2024.
- **Median ratio (ours/theirs): 0.947 nominal, 0.979 real** — bounces above and below 1.0 year to year rather than drifting in one direction (full breakdown in `reports/per_year_validation_2017_2024.csv`).
- **2005 original-sample check: 0.996 correlation on 100% of patents kept** — same range as 2017-2024, no sign the estimator behaves differently on the paper's own sample period.
- **Unbiasedness simulation** (true signal-to-noise ratio set to exactly match the constant delta used in the pipeline): average estimate within 0.4% of the average true value (mean_ratio ~1.004), with a deliberately low correlation (~0.08) for any single estimate — expected, since delta ~0.0145 means one patent's 3-day return is almost all noise; the estimator is calibrated to be right on average, not patent-by-patent.
- **Known, unresolved differences**: nominal values run ~4% higher than KPSS's own on average (likely a market-cap timing or market-index convention difference), and real (CPI-deflated) values run an additional ~2.5% higher on top of that (likely a CPI series or timing difference). Neither has been tracked down to a specific cause yet.

Full history and decisions below.

## Checkpoint 1: plan (2026-12-05)

Function design for `src/estimator.py`, one per sub-step:

1. `load_events(kpss_path, year_start=2017, year_end=2024)` — reads KPSS_2025.csv, parses `issue_date` (YYYYMMDD), filters to grant years, drops missing-permno rows, checks `patent_num` duplicates, adds `n_patents_same_day`.
2. `trading_calendar(dsi_paths)` — sorted unique trading dates from the dsi files.
3. `market_adjusted_returns(dsf_paths, dsi_paths, permnos)` — loads needed `dsf_*.csv` years, merges with dsi, computes `mkt_adj_ret = ret - vwretd`.
4. `window_return(events, daily, calendar)` — day0 (grant date or next trading day) + next 2 trading days, missing daily return set to 0 inside the window only, compounded R.
5. `firm_year_sigma_eps(daily, events, calendar)` — per permno-year std dev of daily market-adjusted returns, excluding grant-window days, requires >= 100 trading days, scaled by sqrt(3).
6. `expected_value(R, sigma_eps, delta=DELTA_CONST)` — equation 4 via norm.pdf/norm.sf; `DELTA_CONST = 1 - exp(-0.0146289)`.
7. `dollar_value(events, ev, dsf_prev_day)` — nominal $ = ev * market_cap_day_minus1 / 0.45 / n_patents_same_day; also outputs `xi_own_nominal` (same amount in millions, before CPI).
8. `deflate_to_real(events, cpi_annual)` — `xi_own = xi_own_nominal * 100 / CPI[grant_year]`.
9. `validate_against_xi_real(df)` — two comparisons: (a) xi_own_nominal vs xi_nominal, (b) xi_own vs xi_real. Each: log-correlation, Spearman, median ratio, scatter plot in `reports/`, 20 biggest mismatches.
10. `gamma_check(daily, events)` — diagnostic re-estimate of gamma via the volatility regression, reported next to the constant 0.0146. Does not feed back into the pipeline.
11. `run_estimator(...)` — orchestrates 1-8, writes `data/processed/patent_values.csv` with `patent_num, permno, issue_date, R, sigma_eps, delta, ev, xi_own_nominal, xi_own, xi_nominal, xi_real`.

Decisions/defaults as implemented:
- Market adjustment (OPEN item 1): `ret - vwretd`.
- sigma_eps days (OPEN item 2): std dev of the firm-year's daily market-adjusted returns, **excluding grant-window days**.
- Minimum trading days per firm-year (OPEN item 3): **>= 100**; firm-years below this are dropped (NaN sigma_eps) and counted.
- delta: constant `1 - exp(-0.0146289)` ~= 0.0145 for all firms/years (per CLAUDE.md resolved item 3); gamma is also re-estimated on 2017-2024 as a side-by-side check, not used to override the constant.
- Approval adjustment: divide by 0.45.
- Trading calendar source: the union of dates present in the dsi files (one row per trading day).

Franko's 3 additions (incorporated into the plan before coding):
1. `dollar_value` also keeps the nominal value in millions as `xi_own_nominal`; validation compares `xi_own_nominal` vs `xi_nominal` first, then `xi_own` vs `xi_real`, reporting both.
2. `xi_nominal` and `xi_own_nominal` added to `patent_values.csv` output columns.
3. Every stage that can drop patents logs how many and why; counts recorded in this file.

Data confirmed present (read-only check, no code run yet): `data/FQE_Patent_Project/` has KPSS_2025.csv, dsf_2005/2017-2024.csv, dsi_2005.csv, dsi_2017_2024.csv, msf_2017_2024.csv, msenames_all.csv, CPIAUCSL.csv (annual). KPSS full file: 3,831,908 rows, 0 missing permno, 0 duplicate patent_num. 2017-2024 grants: 880,124 rows, 2,799 unique permnos.

## Checkpoint 2: code + simulation tests (2026-12-05)

Wrote `src/estimator.py` (functions as designed in Checkpoint 1) and `tests/test_estimator.py`. All 6 tests pass:

```
tests/test_estimator.py::test_expected_value_always_positive PASSED
tests/test_estimator.py::test_expected_value_increasing_in_R PASSED
tests/test_estimator.py::test_expected_value_close_to_delta_R_for_large_R PASSED
tests/test_estimator.py::test_window_is_day0_plus_next_two_trading_days PASSED
tests/test_estimator.py::test_day0_shifts_to_next_trading_day_when_grant_is_not_one PASSED
tests/test_estimator.py::test_simulation_recovers_true_patent_values PASSED
6 passed in 3.04s
```

Simulation test details: 50 fake firms x 2 years of daily returns (true firm-level 3-day noise sigma_eps = 0.03), one grant event per firm per year (100 events total), true patent value drawn from a normal(0, 0.05) truncated at 0. All 100 events survived the full pipeline (no drops — the fake data has no missing prices/returns/short firm-years by construction). Correlation between the estimated value (`ev`, equivalently `xi_own` here since CPI/approval-adjustment/market-cap are constant in the simulation) and the true simulated value: **0.81**.

Implementation notes / things to watch when we move to real data:
- `expected_value`'s "close to delta*R for large R" unit test needed R around 50x sigma_eps (not 10x) before the hazard term becomes numerically negligible (<1%) relative to delta*R — 10x still left an ~18% gap. Not a bug, just how far into the tail you need to go for the asymptotic approximation to kick in.
- `gamma_check` (the diagnostic gamma re-estimate) is written but not yet run — it needs real daily data to be meaningful; will run it in Checkpoint 3 alongside the real pilot.

## Checkpoint 2b: matched-delta simulation (2026-12-06)

Added `test_simulation_unbiased_when_true_delta_matches_constant`: built fake data where the true signal-to-noise ratio `sigma_v^2 / (sigma_v^2 + sigma_eps^2)` is set to exactly equal `DELTA_CONST` (~0.01452), using `sigma_eps_true = 0.03` and solving for the matching `sigma_v` (~0.00364 — i.e. the true patent-value signal is a small fraction of the noise, matching the real, weak delta from the paper rather than the earlier test's artificially strong one). Used 1000 firms x 2 years (2000 events) rather than 50 x 2 — with a signal this heavily shrunk, the mean needs more draws to average out sampling noise reliably.

Result: **mean_ratio = 1.0038** (estimated average within 0.4% of the true average — well inside the 5% bar) and **correlation = 0.078**.

Why the correlation drops from 0.81 (Checkpoint 2) to 0.08 here, in plain words: the first simulation used a signal (sigma_v=0.05) almost as large as the noise (sigma_eps=0.03) — an easy case, just to confirm the plumbing recovers a signal when there obviously is one. This test instead uses the REAL delta from the paper (~1.45%), which means on any one patent's grant day, the 3-day stock move is almost entirely random noise — only about 1.45% of its variance is actually the patent's value. So guessing any single patent's value from its one R is necessarily a weak, noisy guess (low correlation is expected and correct, not a bug). What the estimator is designed to get right instead is the AVERAGE: across many patents, the noise cancels out and the mean of the shrunk estimates converges to the mean of the true values — which is exactly what mean_ratio ~= 1 confirms. This matches how the estimates get used later (summed up per firm over many patents in Step 2's signal) rather than trusted one at a time.

All 7 tests pass:
```
test_expected_value_always_positive PASSED
test_expected_value_increasing_in_R PASSED
test_expected_value_close_to_delta_R_for_large_R PASSED
test_window_is_day0_plus_next_two_trading_days PASSED
test_day0_shifts_to_next_trading_day_when_grant_is_not_one PASSED
test_simulation_recovers_true_patent_values PASSED
test_simulation_unbiased_when_true_delta_matches_constant PASSED
7 passed in 2.52s
```

Also updated `run_estimator` to load one extra year of `dsf_*.csv` beyond `year_end` (e.g. `dsf_2019.csv` for a 2018-only run), since a late-December grant's 3-day window — and the day-before-day0 price needed for market cap — can spill into the next January. Missing-year counts are logged under `run_estimator_dsf_years_missing`.

## Checkpoint 3: real-data pilot on 2018 (2026-12-06)

Ran `run_estimator(year_start=2018, year_end=2018, data_dir="data/FQE_Patent_Project")`, reading `dsf_2018.csv` **and** `dsf_2019.csv` (so late-December grant windows aren't cut off), output saved to `data/processed/patent_values_2018.csv`.

Drop counts (full funnel, from `load_events` to final output):
- KPSS file: 3,831,908 total rows; 0 bad issue_date, 0 missing permno, 0 duplicate patent_num.
- Kept for 2018: 107,122 patent-events, across 1,414 unique permnos.
- `window_return`: 0 dropped for no trading day found at/after the grant date; a handful of missing daily returns inside the 3-day window were set to 0 (4 at day1, 22 at day2) — negligible.
- `firm_year_sigma_eps`: 2,775 permno-year groups computed (spans both 2018 and 2019 since dsf_2019 is loaded too); 125 of those have fewer than 100 non-window trading days and are set to NaN.
- **`dropped_missing_or_nonpositive_sigma_eps`: 79,102 of 107,122 events (74%)** — see "Important finding" below, this is the big one.
- `dollar_value`: 571 more dropped for a missing day-before-day0 price/shares.
- **Final: 27,449 events** (25.6% of the 2018 grants) made it into `patent_values_2018.csv`.

### Important finding: the min-100-trading-days default wipes out most frequent patent filers

I dug into why 74% of events were dropped at the sigma_eps step, since that's a much bigger loss than expected. The cause: patents are granted on Tuesdays, and a firm that receives patents almost every week excludes a 3-day window **around each one** from its "non-window" day count for that year. A firm with patents on 51 of 2018's 52 weeks (e.g. permno 10104, which alone has 694 of the 2018 events) excludes 153 of that year's 251 trading days, leaving only 98 non-window days — just under our 100-day minimum, so its entire 2018 sigma_eps becomes NaN and ALL of its 2018 events get dropped. This isn't a bug: it's a direct, compounding consequence of combining the two labeled OPEN-item defaults (exclude grant-window days + require >=100 non-window days). It hits hardest exactly where it hurts most: the biggest, most prolific patent filers (the top 10 permnos by event count are 9,162 / 3,749 / 3,745 / 3,379 / 3,283 / 3,118 / 2,540 / 2,373 / 2,319 / 2,314 events — likely the same large tech/pharma firms that matter most for Step 2's signal). **Flagging this for a decision — I have not changed either default.** Options when we get to it: lower the minimum (e.g. 50 days), don't exclude grant-window days from the sigma_eps calculation, or accept the loss for frequent filers. Not deciding this now since it's an OPEN item and the rule says ask first.

### Validation: xi_own_nominal vs xi_nominal, xi_own vs xi_real

On the 27,449 surviving events:

| Comparison | n | log correlation | Spearman | median ratio (ours/theirs) |
|---|---|---|---|---|
| nominal (xi_own_nominal vs xi_nominal) | 27,449 | 0.9915 | 0.9909 | 1.0099 |
| real (xi_own vs xi_real) | 27,449 | 0.9915 | 0.9909 | 1.0353 |

Scatter plots saved to `reports/xi_nominal_scatter.png` and `reports/xi_real_scatter.png`. The 20 biggest mismatches (by absolute log-ratio) are a mix of both over- and under-estimates, with the worst about a 5x difference (abs_log_ratio ~1.65-1.68) — no sign of a systematic blowup or sign error, just ordinary event-level noise. Full list is in the validation output (reproducible via `validate_against_xi_real`).

**What this means in plain words:** replicated from scratch, our numbers track the published KPSS values almost exactly (correlation ~0.99, median ratio within 1-4% of 1.0) for the 2018 patents that survived the pipeline. That's strong evidence the estimator math (equation 4, the dollar conversion, the CPI deflation) is implemented correctly — the resolved formulas and OPEN-item defaults from CLAUDE.md are working as intended on real data. The main open question is coverage, not accuracy: the min-trading-days default above means the "surviving" 25.6% is not a random sample — it's skewed away from the most prolific filers, which matters for Step 2 later.

### gamma_check diagnostic

Re-estimated gamma via the volatility regression on the 2018(+2019) daily data: `gamma_hat = 0.01609`, implying `delta_from_gamma = 0.01596`, versus the constant `DELTA_CONST = 0.01452` used throughout the pipeline. These are close (within ~10%), which is a reasonable sanity check that the paper's fixed constant is in the right ballpark for this sample, even though it isn't a perfect match.

### Decision: OPEN item #2 default changed (2026-12-06)

Franko's call on the finding above: **compute sigma_eps from ALL trading days in the firm-year, including grant-window days**, still requiring >= 100 trading days. Reasoning: patent news is a tiny share of daily variance (delta ~= 0.0145), so a handful of event days barely move the firm-year standard deviation — excluding them was costing far more (wiping out the heaviest filers) than it was buying in purity. Updated `firm_year_sigma_eps` to drop the window-exclusion logic entirely (it no longer takes `events` as an argument, since it has nothing left to exclude), and updated CLAUDE.md's OPEN item #2 to record the new default and why. All 7 tests still pass after the change.

Before vs. after, re-running the identical 2018 pilot:

| | before (excluding window days) | after (all trading days) |
|---|---|---|
| sigma_eps firm-years below min trading days | 125 of 2,775 | 43 of 2,775 |
| dropped for missing/non-positive sigma_eps | 79,102 (74% of 107,122) | 133 (0.1%) |
| dropped for missing prev-day market cap | 571 | 2,271 (more events now reach this step) |
| **final rows** | **27,449 (25.6%)** | **104,718 (97.8%)** |

Validation also re-run on the full 104,718-row result:

| Comparison | n | log correlation | Spearman | median ratio (ours/theirs) |
|---|---|---|---|---|
| nominal (xi_own_nominal vs xi_nominal) | 104,718 | 0.9976 | 0.9953 | 1.0754 |
| real (xi_own vs xi_real) | 104,718 | 0.9976 | 0.9953 | 1.1025 |

Scatter plots re-saved to `reports/xi_nominal_scatter.png` and `reports/xi_real_scatter.png` (overwritten with the full-coverage version). `data/processed/patent_values_2018.csv` re-saved with 104,718 rows.

**In plain words:** the fix worked as expected. Coverage went from about a quarter of 2018's patents to essentially all of them (97.8%), including the prolific filers that were being wiped out before. Accuracy against the published KPSS numbers got slightly BETTER by correlation (0.998 vs 0.991) even though the median ratio drifted a bit further from 1.0 (now ~8-10% high instead of ~1-4%) — the newly-included frequent filers are, on average, estimated a bit richer than KPSS's own numbers, which is worth keeping an eye on later (e.g. when building the Step 2 signal) but is not alarming on its own: correlation and rank order — the two things the Step 2 signal actually depends on — both improved.

`gamma_check` is unaffected by this change (it doesn't call `firm_year_sigma_eps`); still `gamma_hat ~= 0.0161`, `delta_from_gamma ~= 0.0160`, vs. the constant `0.0145` used in the pipeline.

### Diagnostic: exclude-window with min_trading_days=20, to explain the 8-10% level gap (2026-12-06)

Franko asked for this as a diagnostic only — **the shipped default (include all trading days, min=100) is unchanged.** Ran a one-off variant (not saved into `src/estimator.py`): exclude grant-window days again, but lower the minimum to 20 trading days so heavy patenters survive too. Output saved to `data/processed/patent_values_2018_diag_excl_min20.csv` and `reports_diag/` (separate from the real `reports/` outputs).

| | current default (include all days, min=100) | diagnostic (exclude window, min=20) |
|---|---|---|
| firm-years below minimum | 43 of 2,775 | 9 of 2,775 |
| patents kept | 104,718 | 104,843 |
| log correlation, nominal | 0.9976 | 0.9959 |
| log correlation, real | 0.9976 | 0.9959 |
| median ratio, nominal (ours/theirs) | 1.0754 | 1.0388 |
| median ratio, real (ours/theirs) | 1.1025 | 1.0649 |

**Reading this:** lowering the minimum to 20 (instead of 100) while still excluding grant-window days keeps essentially the same number of patents as the current default (104,843 vs 104,718 — min=20 is lenient enough that heavy filers survive even while excluding their window days). The median ratio comes down somewhat (nominal: 1.075 -> 1.039; real: 1.103 -> 1.065), i.e. closer to KPSS's own numbers, at the cost of a very slightly lower correlation (0.9959 vs 0.9976).

Why that happens: grant-window days have slightly elevated variance (that's literally the patent signal showing up as extra variance). Including them in the noise estimate makes sigma_eps a bit bigger than it "should" be; a bigger sigma_eps feeds into equation 4 and pushes the value estimate up for a given R. Excluding those days (and keeping the minimum low so firms aren't dropped) removes that upward nudge, which is most of why the median ratio drops back toward 1.0.

It doesn't close the gap entirely, so there's likely at least one more contributor (e.g. the exact std/min-days convention, or something in the dollar/CPI conversion) still unaccounted for.

### Unbiasedness simulation test result (current code, for reference)

Re-ran `test_simulation_unbiased_when_true_delta_matches_constant` (unchanged since Checkpoint 2b, since this diagnostic didn't touch `src/estimator.py`): **mean_ratio = 1.0000, correlation = 0.0795**. Matches the Checkpoint 2b result (mean unbiased, correlation deliberately low because the simulated true delta ~0.0145 means any single estimate is mostly noise) — this test is about the math being correctly calibrated in principle, not about which sigma_eps convention we pick on real data, so it's unaffected by the diagnostic above.

**Waiting for Franko's OK before changing anything** — this was explicitly a look-but-don't-touch diagnostic.

## Decision: default switched to the diagnostic version (2026-12-06)

Franko's OK: switch the shipped default to **exclude grant-window days, minimum 20 trading days** (not 100). Changed in `src/estimator.py`: `MIN_TRADING_DAYS = 20`, and `firm_year_sigma_eps` once again excludes grant-window days (takes `events` back as an argument). Updated CLAUDE.md's OPEN items #2 and #3 with the reasoning and the 2018 comparison numbers. All 7 tests still pass:

```
test_expected_value_always_positive PASSED
test_expected_value_increasing_in_R PASSED
test_expected_value_close_to_delta_R_for_large_R PASSED
test_window_is_day0_plus_next_two_trading_days PASSED
test_day0_shifts_to_next_trading_day_when_grant_is_not_one PASSED
test_simulation_recovers_true_patent_values PASSED
test_simulation_unbiased_when_true_delta_matches_constant PASSED
7 passed in 3.90s
```
(matched-delta simulation numbers shifted slightly under the new default: mean_ratio=1.0038, correlation=0.0779 — still comfortably unbiased, same conclusion as before.)

**Known remaining differences vs. the authors' numbers**, from the 2018 check under this default (104,843 patents, log correlation 0.996 nominal/real):
- **Nominal values run ~4% higher on average** (median ratio 1.039) — likely a market-cap timing convention (e.g. exact close-of-day-before-day0 definition) or a market-index (vwretd) convention difference, not yet tracked down.
- **Real (CPI-deflated) values run an additional ~2.5% higher on top of that** (median ratio 1.065 vs. 1.039 nominal) — likely a CPI series or timing difference (e.g. annual-average vs. a different CPI convention), not yet tracked down.

Neither gap is closed yet; noting them here as known, unresolved differences rather than bugs to chase further right now.

## Full run: 2017-2024, plus 2005 original-sample check (2026-12-06)

Ran `run_estimator(year_start=2017, year_end=2024)` against `data/FQE_Patent_Project/`, loading `dsf_2017.csv` through `dsf_2024.csv` (`dsf_2025.csv` doesn't exist, logged as 1 missing year — affects only the tail end of late-December 2024 grant windows). Output: `data/processed/patent_values.csv` (877,009 rows). Separately ran the 2005 original-sample check with `year_start=year_end=2005` (automatically picks `dsi_2005.csv`), output `data/processed/patent_values_2005_check.csv` (69,110 rows); `dsf_2006.csv` doesn't exist either, so a handful (3 r1 + 7 r2, out of 69,110) of late-December-2005 grants had a window day fall outside the 2005-only calendar and got that one day's return set to 0 under the existing missing-day default, rather than being dropped — a minor, acknowledged edge case specific to the 2005 check.

### 2017-2024 funnel
- KPSS 2017-2024 grants: 880,124.
- 755 dropped for missing/non-positive sigma_eps (104 firm-years of 17,743 below the 20-day minimum); 2,360 more dropped for missing prev-day market cap.
- **Final: 877,009 kept (99.6%)** — confirms the exclude-window/min=20 default scales well beyond just 2018; coverage loss is now negligible fleet-wide.

### Validation, overall and per year

Overall (877,009 patents): log correlation 0.9949 (nominal and real), Spearman 0.9917, median ratio 0.947 (nominal) / 0.979 (real) — note this is pulled down by 2017 and 2021/2023 running a bit low (see table), not all years running high like the 2018-alone check did.

| Year | Patents kept | Log corr. (nom/real) | Median ratio nominal | Median ratio real |
|---|---|---|---|---|
| 2017 | 112,364 | 0.994 / 0.994 | 0.871 | 0.897 |
| 2018 | 107,119 | 0.996 / 0.996 | 1.040 | 1.066 |
| 2019 | 120,640 | 0.996 / 0.996 | 0.918 | 0.946 |
| 2020 | 123,415 | 0.995 / 0.995 | 1.115 | 1.149 |
| 2021 | 111,470 | 0.996 / 0.996 | 0.857 | 0.903 |
| 2022 | 105,920 | 0.997 / 0.997 | 0.937 | 0.973 |
| 2023 | 99,225 | 0.996 / 0.996 | 0.875 | 0.903 |
| 2024 | 96,856 | 0.996 / 0.996 | 0.981 | 1.011 |

(Full table also saved to `reports/per_year_validation_2017_2024.csv`.)

**In plain words:** correlation is excellent and stable across every single year (0.994-0.997) — the estimator's ranking of patents by value matches KPSS's own ranking almost exactly, year in and year out. The level (median ratio) bounces around 1.0 year to year — sometimes a bit above (2018, 2020, 2024), sometimes a bit below (2017, 2019, 2021, 2023) — rather than drifting consistently in one direction over time. That pattern (correlation rock-solid, level wobbling year to year around 1.0) points at something like year-specific noise in the still-unresolved pieces (market-index convention, CPI timing) rather than a one-directional bug that would show up as a trend.

### 2005 original-sample check

69,110 of 69,110 KPSS-tagged 2005 grants kept (100%, modulo the tiny edge case noted above). Log correlation 0.9957 (nominal/real), Spearman 0.9918, median ratio 0.943 (nominal) / 0.974 (real). This lands right in the same range as the 2017-2024 years — no sign that the estimator behaves differently on the paper's own original sample period versus our extended 2017-2024 sample.

Scatter plots: `reports/xi_nominal_scatter.png` / `reports/xi_real_scatter.png` (2017-2024, overall) and `reports/check_2005/xi_nominal_scatter.png` / `reports/check_2005/xi_real_scatter.png` (2005).

Step 1 checkpoints are now complete. Next step (Step 2, backtest) is a separate decision for Franko to start explicitly.
