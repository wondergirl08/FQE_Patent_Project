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
_None yet._
