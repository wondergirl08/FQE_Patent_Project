# Test Protocol: Patent Value and Future Stock Returns

**Frozen before any backtest was run. Committed: December 1, 2026.**
Any change after this commit must be logged in the "Deviations" section below, with the date and the reason.

## Research question
Does a firm's recent patent value, measured with the Kogan, Papanikolaou, Seru, and Stoffman (2017) patent values, predict its future stock returns after controlling for standard risk factors?

## Data
- **Patent values:** authors' extended file `KPSS_2025.csv` (`patent_num`, `issue_date`, `permno`, `xi_real`).
- **Patent-to-firm links:** `Match_patent_permco_permno_2025.csv`, used to verify the `permno` in the patent file.
- **Stock data:** CRSP monthly stock file (returns, price, shares outstanding) and CRSP share and exchange codes, via WRDS.
- **Factors:** Fama-French 5 factors and momentum, monthly, via WRDS.

## Sample
- **Test period:** monthly returns from January 2018 through December 2024, or through the last full year covered by the patent file if earlier.
- **Universe:** CRSP common stocks (share codes 10 and 11) listed on NYSE, AMEX, or Nasdaq (exchange codes 1, 2, 3), with price of at least $5 at portfolio formation.

## Signal (point-in-time rules)
1. A patent enters the signal only from the **end of the month after its grant date**. No patent is used before it was public.
2. Firm links come from the patent file as provided by the authors and are checked against the match file. Patents with no `permno` are dropped.
3. **No citation-based features.** Citations accumulate for years after a grant and would leak future information.
4. **Signal for firm i at month-end t:** the sum of `xi_real` for all of firm i's patents that entered the signal in the 12 months ending at t, divided by firm i's market capitalization at t.
5. Firms with no patents in the window are excluded from the sort, not placed in the bottom group.

## Portfolios
- At each month-end t, sort eligible firms into **deciles** on the signal.
- Hold for month t+1. Rebalance monthly.
- **Long-short portfolio:** top decile minus bottom decile.
- Report both **value-weighted** (by market cap at t) and **equal-weighted** versions. Value-weighted is the primary result.

## Tests
1. Average monthly return of each decile and of the long-short portfolio, with Newey-West t-statistics (6 lags).
2. **Factor spanning:** regress long-short returns on the Fama-French 5 factors plus momentum. The test statistic is the intercept (alpha) and its Newey-West t-statistic.
3. Cumulative return chart of the long-short portfolio.

## Pilot (already completed)
- 100 patents sampled at random (seed 42) from grants in 2018 or later, matched to CRSP monthly returns in their first tradable month.
- Patent-to-firm links checked for duplicates and disagreements between the patent file and the match file.

## Run rule
- The full test is run **once** on the period above. No changes to the signal, window, filters, or weighting after seeing results.
- Any additional analysis is labeled exploratory and reported separately from the main result.
- Results are reported whatever they show, including no significant alpha.

## Roles
- **Franko Marku:** signal construction, portfolio sorts, backtest, factor regressions.
- **Jannatul (Jami):** data pipeline, WRDS pulls, patent-to-firm matching.

## Deviations
- **2026-12-06 — Signal source.** The primary backtest uses our own replicated patent values (`xi_own` from `data/processed/patent_values.csv`, Step 1) as the signal, not the authors' `xi_real` as the Data section above specifies. Reason: the whole point of this project is to test our own re-estimated values. `xi_real` is still run, as a pre-specified secondary/robustness test, not dropped.
- **2026-12-06 — Delisting rule, restated in CIZ terms.** CRSP's new CIZ delisting file (`delist_2017_2024_ciz.csv`) has no `dlstcd`/`dlret` columns. The old "performance-related delisting (dlstcd 500-599) with missing delisting return gets -30%" rule is restated as: `delactiontype == "GDR"` (confirmed equivalent to the old 500s bucket via the old dlstcd first-digit structure) with missing `delret` gets -30%. See CLAUDE.md's "CIZ delisting mapping" section for the full mapping. A missing delisting return on any other delisting type (merger, exchange move, liquidation) is set to 0, keeping the stock's regular return.
- **2026-12-06 — Factor source.** Fama-French 5 factors and momentum are from Ken French's data library directly (`F-F_Research_Data_5_Factors_2x3.csv`, `F-F_Momentum_Factor.csv`), not pulled via WRDS as the Data section above states. Same numbers, different download path.
- **2026-12-06 — Patent value estimator added as Step 1.** The Data section above only listed the authors' `xi_real` plus CRSP monthly data. An entire upstream estimation step was added before the backtest: Step 1 builds our own patent values from CRSP daily data, using the KPSS (2017) Section II.D method, with constants (the signal-to-noise ratio, the approval adjustment, the CPI deflation) sourced from the authors' replication kit. This is what produces `xi_own`, the signal used above.
- **2026-12-06 — Pilot correction.** The "Pilot (already completed)" section's claimed 100-patent random sample never actually ran: the `issue_date` parse used an incorrect date format, producing all-missing dates and a runtime error before any output was produced. The Step 1 pilot on 2018 grants (`docs/step1_estimator_notes.md`, Checkpoint 3) replaced it as the actual pilot validation for this project.
- **2026-12-06 — Permco market cap.** Market cap = `abs(prc) * shrout`, summed over whichever permnos ARE available in `msf` per permco. `msf` was pulled filtered to patent-bearing permnos only, so an unpatented sibling share class, if any, is invisible to us and permco market cap is a lower bound for such firms; the measurable overlap in the data we do have is small (9 of 3,386 permcos), but the fully-invisible case can't be sized with current data.

All entries above this line were decided and logged before any backtest was run.

- **2026-12-06**: during the main run, the code crashed on rows with missing prc or shrout in msf before producing any output. Fix: drop those rows, as already specified in CLAUDE.md's cleaning rules. The run was then completed once.
