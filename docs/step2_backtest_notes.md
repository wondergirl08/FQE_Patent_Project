# Step 2 signal/backtest — running notes

Notation: see the Notation section in README.md (xi_own = ξ^own, xi_real = ξ^KPSS, xi_nominal = ξ^KPSS_nom).

## Checkpoint 1: plan (2026-12-06)

### Data check before planning
- `data/processed/patent_values.csv` (Step 1 output): `patent_num, permno, issue_date, R, sigma_eps, delta, ev, xi_own_nominal, xi_own, xi_nominal, xi_real`. 877,009 rows, 2017-2024.
- `msf_2017_2024.csv`: `permno, permco, date, ret, retx, prc, shrout`, monthly, patent-firm permnos only.
- `msenames_all.csv`: `permno, namedt, nameendt, shrcd, exchcd` — permno-level only, no permco column.
- `Match_patent_permco_permno_2025.csv`: `patent_num, permco, permno` — the only permco source tied to specific patents.
- Checked `msf`: 3,386 distinct permcos, only **9** have more than one permno visible in msf itself.

### Market cap by permco — the gap, and how it's handled
`msf` was pulled filtered to patent-bearing permnos only (same restriction `pull_wrds.py` uses). So if a permco has a share class that never received a patent, that class's price/shares never got pulled — permco-level market cap built from `msf` alone is a **lower bound** for any such firm, and we have no way to detect it from the data we have (`msenames_all.csv` has no permco column, so there's no independent sibling-share-class check).

What the multi-permno count above tells us: among permcos that DO have patents, overlapping multi-class coverage already visible in `msf` is rare (9 of 3,386, ~0.3%) — so the known, measurable part of this problem is small. The unmeasurable part (a sibling class that never patented and was never pulled) can't be sized with current data.

**Proposed handling:** compute permco market cap as the sum of `abs(prc)*shrout*1000` over whichever permnos for that permco ARE present in `msf` at that month-end (best available, not a true fix). For the few permco-months with more than one permno, designate the one with the larger market cap that month as the "primary" permno, and use ITS price (for the >=$5 filter) and ITS share/exchange codes (for the universe filter) to represent the firm — one consistent convention rather than separately improvising for price vs. codes. Flag this as a logged limitation (see Deviations draft below); if results are sensitive to it later, the fix would be a supplementary WRDS pull of all permnos under these permcos, not a code change.

### Proposed functions

**`src/signal.py`**
- `load_patent_values(path, value_col)` — read `patent_values.csv`, keep `patent_num, permno, issue_date, value_col` (value_col = `xi_own` primary, `xi_real` secondary).
- `attach_permco(patents, match_path, log)` — merge on `patent_num` with the match file to get `permco`; cross-check the match file's `permno` against `patent_values`' own `permno` for the same `patent_num` and log disagreements rather than silently resolving them (same convention Step 1 used for the KPSS/match-file check).
- `patent_entry_month(patents)` — `entry_month` = month-end of the month AFTER the grant month (e.g. a March grant enters at the end of April).
- `trailing_signal(patents_with_entry, market_cap_panel, month_ends, window_months=12)` — for each `(permco, t)`: numerator = sum of `value_col` for that permco's patents with `entry_month` in the trailing 12 months ending at `t`; denominator = permco market cap at `t`. Permco-months with zero patents in the window are dropped entirely (not zero-signal — matches CLAUDE.md/PROTOCOL.md rule 3/5).

**`src/portfolios.py`**
- `permco_market_cap_panel(msf)` — permno-level market cap per month, grouped/summed to permco, plus the "primary permno" (largest market cap that month) per permco-month.
- `point_in_time_codes(msenames, primary_permno_panel)` — look up `shrcd`/`exchcd` for the primary permno at date `t` using `namedt <= t <= nameendt`.
- `apply_universe_filters(panel)` — keep `(permco, t)` where the primary permno's `shrcd` in {10, 11}, `exchcd` in {1, 2, 3}, and primary permno's `abs(prc) >= 5`.
- `assign_deciles(signal_panel)` — each month-end `t`, among permcos with both a usable signal and passing the universe filter, rank by signal and cut into deciles. **Convention:** decile 10 = highest signal (the long leg), decile 1 = lowest signal (the short leg). Tie-handling and a minimum-firms-per-month floor are not specified anywhere — proposing standard rank-based quantile cuts and (say) requiring at least 10 eligible firms in a month to form deciles, flagged as a default to confirm, not a silent guess.
- `delisting_adjusted_return(msf, delist_ciz)` — for the primary permno, in its delisting month: `(1+ret)*(1+delret)-1`, treating missing `ret` as 0 only if `delret` exists; if `delret` is missing AND `delactiontype == "GDR"`, use -30% (the CIZ-restated rule from CLAUDE.md); if `delret` is missing and NOT GDR, flag it and ask rather than guessing.
- `holding_returns(deciles_at_t, returns_at_t_plus_1, weighting)` — decile-level return for month `t+1`, using firms assigned at `t`; `weighting` = `"value"` (market cap at `t`) or `"equal"`.
- `long_short_returns(decile_returns)` — decile 10 minus decile 1, each month.

**`src/backtest.py`**
- `newey_west_mean(returns, lags=6)` — mean return and its Newey-West (HAC, 6 lags) t-statistic.
- `spanning_regression(long_short, factors, lags=6)` — regress long-short returns on Mkt-RF, SMB, HML, RMW, CMA, Mom; report alpha and its Newey-West t-stat, plus each factor loading and its t-stat.
- `cumulative_return_chart(long_short, outpath)` — compounded cumulative return of the long-short series, saved as a line chart under `reports/`.
- `run_backtest(patent_values_path, data_dir, value_col, weighting, start="2018-01", end="2024-12", log)` — orchestrates the full pipeline end to end; logs drop counts at every stage.

### Final PROTOCOL.md Deviations text (applied — see diff below)

Franko asked for 3 more items (5, 6, 7) on top of the 4 drafted above. Item 7 (market cap formula + limitation) restates item 4 (my own suggested addition) almost word for word, so rather than log the same fact twice, I merged Franko's exact wording into that one entry instead of adding a near-duplicate bullet — flagging this here in case Franko wants them split back into two separate entries.

Final text (6 entries, all dated 2026-12-06, plus a closing line):

> ### Deviations
> - **2026-12-06 — Signal source.** The primary backtest uses our own replicated patent values (`xi_own` from `data/processed/patent_values.csv`, Step 1) as the signal, not the authors' `xi_real` as the frozen protocol's Data section specifies. Reason: the whole point of this project is to test our own re-estimated values. `xi_real` is still run, as a pre-specified secondary/robustness test, not dropped.
> - **2026-12-06 — Delisting rule, restated in CIZ terms.** CRSP's new CIZ delisting file (`delist_2017_2024_ciz.csv`) has no `dlstcd`/`dlret` columns. The old "performance-related delisting (dlstcd 500-599) with missing delisting return gets -30%" rule is restated as: `delactiontype == "GDR"` (confirmed equivalent to the old 500s bucket via the old dlstcd first-digit structure) with missing `delret` gets -30%. See CLAUDE.md's "CIZ delisting mapping" section for the full mapping.
> - **2026-12-06 — Factor source.** Fama-French 5 factors and momentum are from Ken French's data library directly (`F-F_Research_Data_5_Factors_2x3.csv`, `F-F_Momentum_Factor.csv`), not pulled via WRDS as the frozen protocol's Data section states. Same numbers, different download path.
> - **2026-12-06 — Patent value estimator added as Step 1.** The frozen protocol's Data section only listed the authors' `xi_real` plus CRSP monthly data. An entire upstream estimation step was added before the backtest: Step 1 builds our own patent values from CRSP daily data, using the KPSS (2017) Section II.D method, with constants (the signal-to-noise ratio, the approval adjustment, the CPI deflation) sourced from the authors' replication kit. This is what produces `xi_own`, the signal used above.
> - **2026-12-06 — Pilot correction.** The "Pilot (already completed)" section's claimed 100-patent random sample never actually ran: the `issue_date` parse used an incorrect date format, producing all-missing dates and a runtime error before any output was produced. The Step 1 pilot on 2018 grants (`docs/step1_estimator_notes.md`, Checkpoint 3) replaced it as the actual pilot validation for this project.
> - **2026-12-06 — Permco market cap.** Market cap = `abs(prc) * shrout`, summed over whichever permnos ARE available in `msf` per permco. `msf` was pulled filtered to patent-bearing permnos only, so an unpatented sibling share class, if any, is invisible to us and permco market cap is a lower bound for such firms; the measurable overlap in the data we do have is small (9 of 3,386 permcos), but the fully-invisible case can't be sized with current data.
>
> All of the above were decided and logged before any backtest was run, consistent with the Run rule above.

**Stopping here per the plan — waiting for Franko's OK before continuing to Checkpoint 2.**

## Checkpoint 2: code and tests on fake data (2026-12-06)

Wrote `src/signal.py`, `src/portfolios.py`, `src/backtest.py` per the Checkpoint 1 function list. One design note that came up while coding: delisting is a per-permno event in the raw data (CRSP's `delret`/`delactiontype` are keyed by permno), so `delisting_adjusted_return` works directly on `msf`'s own `permno`/`ret` columns rather than on the permco-level panel; `holding_returns` then looks up the realized return for the specific `primary_permno` that was locked in at formation time `t`, not a re-aggregated permco figure — this keeps the "primary permno represents the firm" convention consistent from formation straight through to the realized return.

`tests/test_step2.py` — 9 tests, covering exactly what was asked:
```
test_march_grant_enters_at_end_of_april PASSED
test_patent_not_in_signal_before_its_entry_month PASSED
test_firm_with_no_patents_is_excluded_not_zero PASSED
test_delisting_return_combined_with_known_delret PASSED
test_delisting_missing_delret_gdr_uses_minus_30_percent PASSED
test_delisting_missing_delret_non_gdr_is_flagged_not_guessed PASSED
test_deciles_assigned_correctly PASSED
test_month_with_too_few_firms_is_skipped PASSED
test_long_short_is_top_minus_bottom PASSED
9 passed in 0.77s
```
Plus the 7 Step 1 tests still pass (16 passed total, no regressions).

Also ran a one-off smoke test of the full `run_backtest` orchestrator on tiny synthetic data (30 firms, sparse random patents, 8 years of fake monthly returns) — not committed as a pytest, just a sanity check before trusting it on the real 877,009-row file. It ran without errors end to end. Only 12 of the requested months survived in that smoke test, but that's an artifact of how I generated the fake data (patents only granted in the first 2 of 8 years, so the trailing-12-month signal runs dry and months get skipped for too few eligible firms well before the test range ends) — not a pipeline bug, and not representative of the real data (patents arrive continuously 2017-2024).

**Stopping here — waiting for Franko's OK before Checkpoint 3 (the real run).**

## Decision: non-GDR missing delisting return uses 0, not flagged-only (2026-12-06)

Changed `delisting_adjusted_return` in `src/portfolios.py`: when `delret` is missing and `delactiontype != "GDR"`, use 0 (keep the stock at its regular return for that month) instead of leaving the combined return unresolved. Reasoning: a non-performance-related delisting (merger, exchange move, liquidation) with no reported delisting return has no evidence of an extra price impact beyond the already-captured regular return, unlike the GDR case where -30% is a deliberate proxy for an assumed-bad outcome. These rows are still returned in `flagged_df` for visibility — nothing is silently hidden, it's just no longer excluded from the return series. Updated `test_delisting_missing_delret_non_gdr_is_flagged_not_guessed` to `test_delisting_missing_delret_non_gdr_uses_zero_keeps_regular_return`. Re-ran the full suite: all 16 tests still pass (7 Step 1 + 9 Step 2).

Note: PROTOCOL.md's existing delisting-rule deviation entry doesn't mention this non-GDR sub-case explicitly — leaving that entry as-is unless Franko wants it expanded, since "ask before changing PROTOCOL.md" applies here too.

(Update: Franko added this sentence to PROTOCOL.md's delisting deviation himself before the Checkpoint 2 commit: "A missing delisting return on any other delisting type (merger, exchange move, liquidation) is set to 0, keeping the stock's regular return." Committed in `5dfb6351` "Freeze Step 2 code before the main backtest run", pushed to origin/main.)

## Bug found running on real data (2026-12-06)

`permco_market_cap_panel` crashed (`KeyError: '[nan] not in index'`) the first time it ran on real `msf` data: `idxmax()` on a permco-month group where every permno has a missing `prc`/`shrout` returns NaN as the index, which then fails the `.loc` lookup. Root cause: `msf` has 3,355 rows with missing `prc` and 820 with missing `shrout` — not something the fake-data tests exercised. Fixed by dropping rows with missing or zero `prc`/`shrout` before computing market cap (CLAUDE.md's existing "Data cleaning rules" already called for this; the Step 2 code just hadn't applied it yet), logged as `permco_market_cap_dropped_missing_or_zero_prc_shrout`. Added a regression test (`test_market_cap_panel_handles_missing_prc_shrout`) confirming a permco where every permno is missing gets dropped cleanly rather than crashing. Full suite: 17 passed (7 Step 1 + 10 Step 2).

## Checkpoint 3: the main run (2026-12-06)

Ran all 4 combinations (`xi_own`/`xi_real` x value/equal-weighted) on the real data, `start=2017-12-31` (first signal) through `end=2024-11-30` (last formation month, holding return realized Dec 2024) — this produces holding-period returns for exactly Jan 2018 through Dec 2024, 84 months, matching PROTOCOL.md's test period.

**Requested checks:**
- **Months with too few eligible firms: 0** (`assign_deciles_dropped_thin_months: 0`, all 4 runs). Every one of the 84 months had at least `min_firms=10` eligible firms to form deciles.
- **First signal coverage:** confirmed directly — `entry_month` in the patents data starts at **2017-02-28** (not January), because a January 2017 grant would need a December 2016 grant to produce a January entry, and the data starts in 2017. So the trailing-12-month signal at **end of Dec 2017** only sums entries from Feb-Dec 2017 — **11 months of patent entries, not 12** — before the window is calendar-complete from Jan 2019 onward (once a full 12 months of 2017-2018+ entries exist). This affects only the very first signal date; it's a known, minor edge effect of "data starts in 2017," not a bug.

**Drop funnel (same for all 4 runs — weighting/value_col don't affect it):**
- `permco_market_cap_dropped_missing_or_zero_prc_shrout`: 3,355 msf rows
- `universe_filter_dropped`: 90,426 of 244,084 permco-months (share code / exchange code / price filter)
- `trailing_signal_dropped_missing_market_cap`: 5,292 permco-months with patents but no market cap that month
- `eligible_dropped_not_in_universe`: 43,150 permco-months with a signal but failing the universe filter
- `delisting_events_matched`: 779 (all of them); 15 missing-delret GDR got -30%, 1 missing-delret non-GDR got 0
- `holding_returns_*_missing_realized_return`: 22 (assigned to a decile at t but no realized return found at t+1)
- **Final: 84 long-short months** (Jan 2018 - Dec 2024) for every one of the 4 runs.

### Primary result: xi_own, value-weighted

| Decile | Mean monthly return |
|---|---|
| 1 (lowest signal) | 0.790% |
| 2 | 0.572% |
| 3 | 0.935% |
| 4 | 0.773% |
| 5 | 1.120% |
| 6 | 0.883% |
| 7 | 0.681% |
| 8 | 1.230% |
| 9 | 1.638% |
| 10 (highest signal) | 1.328% |

**Long-short (10 minus 1):** mean = **0.537%/month**, Newey-West (6 lag) **t = 1.19** (n=84) — not statistically significant on its own.

**FF5 + momentum spanning regression** (n=84):

| | Coefficient | NW t-stat |
|---|---|---|
| **alpha** | **+0.60%/month (~7.25%/yr)** | **+2.14** |
| Mkt-RF | +0.079 | +1.07 |
| SMB | -0.397 | -2.19 |
| HML | -0.319 | -3.29 |
| RMW | -0.387 | -2.17 |
| CMA | -0.507 | -2.60 |
| Mom | -0.543 | -4.94 |

Chart: `reports/long_short_cumulative_xi_own_value.png`.

### Secondary results (pre-specified)

| Run | Long-short mean/mo | NW t | Alpha/mo | Alpha NW t |
|---|---|---|---|---|
| xi_own, equal-weighted | 0.714% | 1.29 | +0.69% | +1.49 |
| xi_real, value-weighted | 1.009% | 2.00 | +1.01% | +3.04 |
| xi_real, equal-weighted | 0.730% | 1.50 | +0.69% | +1.62 |

Charts: `reports/long_short_cumulative_xi_own_equal.png`, `reports/long_short_cumulative_xi_real_value.png`, `reports/long_short_cumulative_xi_real_equal.png`.

### Plain-words interpretation (reported as-is, per the Run rule)

The raw long-short return (just "top decile minus bottom decile, no adjustment") is **not** statistically significant for the primary xi_own/value-weighted spec (t=1.19) — on its own, buying high-signal firms and shorting low-signal firms doesn't clear the usual significance bar.

But once that spread is run through the FF5+momentum regression, a **statistically significant positive alpha emerges (t=2.14)**, and it's *bigger* in annualized terms (~7.25%/yr) than the raw spread. That combination — insignificant raw spread, significant alpha — makes sense together: the regression's negative loadings on SMB, HML, RMW, CMA, and especially Momentum (all loadings negative, Momentum's t=-4.94) show the long-short portfolio has been *tilted against* several factors that were themselves doing well or poorly over this period. Once the regression nets out that drag, what's left (the alpha) is larger and clearer than the raw number suggested. In plain terms: patent-value exposure alone doesn't look like a free lunch, but once you control for what kind of stocks (size, value, profitability, investment, momentum tilt) the strategy happened to hold, there's a positive return left over that those factors don't explain.

The pattern holds up, and gets stronger, under xi_real (the authors' own numbers): alpha t=3.04, the strongest of the four runs. That's a reassuring cross-check — our own re-estimated values and the published ones point the same direction, with xi_real actually a bit more significant. The equal-weighted versions are weaker (alpha t~1.5 for both), suggesting the effect leans on larger/more liquid names rather than being spread evenly across the whole universe, though the loadings on Mkt-RF turn notably more positive under equal-weighting too (consistent with equal-weighting pulling in more small, higher-beta names).

None of this was cherry-picked after the fact — all 4 runs, the full decile table, and both the raw spread and the spanning regression are reported together, exactly as PROTOCOL.md's Run rule requires. Per that rule, this is the single run: no changes to the signal, window, filters, or weighting will be made now that results have been seen.

## EXPLORATORY: rank-weighted long-short (CLAUDE.md Step 2 item 10b) (2026-12-06)

**This is an exploratory test, not part of the frozen main result above.** PROTOCOL.md's Run rule applies to the decile value-weighted test only; this was pre-specified as an exploratory follow-up and is reported separately, after the main result, without changing it.

Method (CLAUDE.md item 10b): each month, rank eligible firms on the `xi_own` signal; weight = rank - average rank; scale so the positive (long) weights sum to +1 and the negative (short) weights sum to -1. Same universe, filters, dates, and holding rule as the main test (reused the exact same `trailing_signal` / universe-filter / delisting-adjustment functions, same `eligible` panel of 80,093 permco-months, same Jan 2018 - Dec 2024 period, same 22 holding-return lookups missing). Implemented in `src.portfolios.rank_weighted_long_short_returns`, tested in `tests/test_step2.py`.

| | Rank-weighted (exploratory) | Main: value-weighted decile 10-1 |
|---|---|---|
| Monthly mean | 0.476% | 0.537% |
| Newey-West t (raw) | **1.93** | 1.19 |
| FF5+momentum alpha/mo | 0.38% (~4.60%/yr) | 0.60% (~7.25%/yr) |
| Alpha Newey-West t | 1.81 | **2.14** |

Chart: `reports/rank_weighted_cumulative_exploratory.png` (filename and title both say EXPLORATORY).

**In plain words:** the rank-weighted version tells the same basic story as the main decile test — positive raw return, positive alpha, both driven by the same negative tilt against momentum (Mom loading -0.185, t=-2.33, vs -0.543, t=-4.94 in the main test). The raw spread is actually *more* significant here (t=1.93 vs 1.19) since rank-weighting uses every eligible firm's signal strength instead of only the top/bottom decile, giving more statistical power to the raw number. But the alpha is a bit *weaker* (t=1.81 vs 2.14) — using signal strength directly, rather than a sharp top/bottom cutoff, pulls in some of the eligible universe closer to the middle, diluting the pure extreme-decile effect a little. Both tests point the same direction; neither contradicts the other, and the main result (decile, value-weighted) is unchanged.
