# FQE Patent Project

## Project overview
Paper: Kogan, Papanikolaou, Seru and Stoffman (2017), "Technological Innovation, Resource Allocation, and Growth," Quarterly Journal of Economics 132(2). Often called KPSS.

Core idea: the dollar value of a patent can be measured from the stock market's reaction when the patent is granted. The firm's 3-day idiosyncratic return after the grant date is treated as patent value plus noise, and the patent value is filtered out using a signal-to-noise ratio.

This is an FQE (Baruch College club) Alternative Data Desk project with three steps:
1. Step 1, Estimator: replicate the KPSS method and produce our own dollar value for every patent granted 2017-2024. Validate against the authors' published values (xi_real).
2. Step 2, Backtest: build a monthly firm-level signal from our patent values and test a long-short decile strategy, including whether its alpha survives the Fama-French 5 factors plus momentum.
3. Step 3, Live pipeline prototype: now in scope (as of 2026-12-06). A small forward-looking prototype on a ~20-firm watchlist, separate from the frozen Step 2 test and making no performance claims.

Research question: does a firm's recent patent value predict its future stock returns after controlling for standard risk factors?

Main contribution: re-estimating KPSS patent values ourselves and testing whether the signal still predicts returns out of sample (2018-2024), years after the paper was published. A clean result either way is the finding.

Team: Franko owns the estimator, signal and backtest. Jami owns the data pipeline (WRDS pulls, patent-to-firm matching). Deadline is about one week: prefer simple, correct, tested code over completeness. Franko is learning as he goes: explain each change in plain words.

## Paths
- Code: this folder (GitHub clone of wondergirl08/FQE_Patent_Project)
- data/FQE_Patent_Project/ is a symlink to Franko's Google Drive folder; this is where all data files live. Never commit anything in data/.
- Outputs: data/processed/ for intermediate files, reports/ for tables and charts, docs/ for step notes.

## Data we have
All files below are in data/FQE_Patent_Project/.
- KPSS_2025.csv: patent_num, permno, issue_date, filing_date, xi_nominal, xi_real (authors' value per patent, millions of real dollars), cites. issue_date is stored as YYYYMMDD.
- Match_patent_permco_permno_2025.csv: patent_num, permco, permno. Use to check permno in the KPSS file.
- Match_patent_cpc_2025.csv: technology classes. Not used yet.
- dsf_2017.csv to dsf_2024.csv, and dsf_2005.csv: permno, date, ret, prc, shrout (daily CRSP, one file per year). Daily data starts 2017-01-01, so 2017 grants in the first days of January lack a prior-day price.
- dsi_2017_2024.csv and dsi_2005.csv: date, vwretd (daily market return)
- msf_2017_2024.csv: permno, permco, date, ret, retx, prc, shrout (monthly, patent firms only)
- msenames_all.csv: permno, namedt, nameendt, shrcd, exchcd
- CPIAUCSL.csv: CPI from FRED, base 1982-84 = 100. This file is annual (one row per year), not monthly.
- delist_2017_2024_ciz.csv: CRSP delisting data in the new CIZ format, 779 rows, 2017-2024. All 22 variables: delactiontype, permno, delistingdt, primaryexch, nasdissuno, siccd, deldtprc, deldtprcflg, delstatustype, delreasontype, delpaymenttype, delpermno, delpermco, delret, delretmisstype, delnextdt, delnextprc, delnextprcflg, delamtdt, deldivamt, deldistype, deldlydt. (Step 2 only.) See "CIZ delisting mapping" below for how this replaces the old dlstcd/dlret columns.
- F-F_Research_Data_5_Factors_2x3.csv: Fama-French 5 factors, columns Mkt-RF, SMB, HML, RMW, CMA, RF, in percent. Monthly rows first (date as YYYYMM, e.g. 196307-202609), then an "Annual Factors" header, then annual rows (date as YYYY). (Step 2 only.)
- F-F_Momentum_Factor.csv: momentum factor, column Mom, in percent. Same layout as the 5-factor file: monthly rows (YYYYMM, 192701-202609) then an "Annual Factors" section with yearly rows (YYYY). Missing data is coded -99.99 or -999, not blank. (Step 2 only.)

## CIZ delisting mapping
`delist_2017_2024_ciz.csv` is CRSP's newer format and has no `dlstcd` or `dlret` column — PROTOCOL.md's old rule ("performance-related delistings, old codes 500-599, get -30% when delret is missing") needs restating in the new columns:
- The old numeric `dlstcd` ranges become two CIZ columns: `delactiontype` (broad category: MER=merger, GEX=exchange move, GLI=liquidation, GDR=dropped) and `delreasontype` (a detailed sub-reason, only populated when delactiontype=GDR; for MER/GEX/GLI it's just UNAV since no finer reason applies).
- **`delactiontype == "GDR"` is the CIZ equivalent of the old "500-599" bucket** — being dropped by the exchange for failing to meet requirements, which is exactly the performance-related case the old rule targeted. In our 2017-2024 file, every GDR row has a specific `delreasontype` (FING, BKPY, CORQ, DELQ, INSC, DERE, EQRQ, PUBI, INSF, DEEX, MVOT, SERQ, SHLD, or VIO — things like bankruptcy, insufficient capital, failure to meet financial/equity guidelines, rule violations); MER/GEX/GLI rows are mergers, exchange moves, and liquidations, which are NOT what the old rule meant by "performance-related."
- So the restated rule: **when `delactiontype == "GDR"` and `delret` is missing, use -30%.** In this file that's 15 of 779 rows (one more missing-delret row is `delactiontype == "GLI"`, a liquidation — outside the old rule's intent, so it should NOT automatically get -30%; flag it instead and ask rather than guessing).
- `delretmisstype` (DM/DG/DP on the missing-delret rows here, MV on a few non-missing ones) is CRSP's own flag for why/how `delret` is or isn't populated; treat it as informational, not as the trigger for the -30% rule.

This mapping is from reading the file's own columns and cross-tabulating delactiontype against delreasontype, not from CRSP's official CIZ documentation (not available here) — treat it as a reasonable working interpretation to sanity-check against the actual CRSP docs before Step 2 relies on it. **Confirmed** by the old `dlstcd` numeric structure: first digit 2 = merger, 3 = exchange, 4 = liquidation, 5 = dropped — matching delactiontype's MER/GEX/GLI/GDR one-for-one, so GDR = the old 500s bucket is correct, not just an inference from this file alone.

## Step 1: Estimator
1. Events: patents in KPSS_2025.csv granted 2017-2024 with a permno. Grant date = issue_date (grants happen on Tuesdays). Count patents per permno per grant date.
2. Join patents to CRSP daily on permno and date. Never match by company name.
3. Daily idiosyncratic return = firm ret minus market vwretd.
4. Event window: day 0 = the grant date, or the next trading day if the market was closed, plus the next 2 trading days. 3 trading days in total, no days before the grant. R = compounded: R = (1+r0)(1+r1)(1+r2) - 1, using market-adjusted daily returns; a missing daily return is set to 0.
5. Noise level sigma_eps for each firm-year = daily volatility of the firm-year's market-adjusted returns x sqrt(3). Which days go into that daily volatility is still OPEN.
6. Signal-to-noise delta = 1 - exp(-0.0146289), about 0.0145, a constant for all firms and years (not estimated per firm-year). As a check, also re-estimate gamma on 2017-2024 with the volatility regression below and report it next to 0.0146.
7. Expected patent value E[v|R] from equation 4, for each firm-grant-date event.
8. Dollar value per patent = E[v|R] x market cap at the close of the day before day 0 (abs(prc) x shrout x 1000, since shrout is in thousands) / 0.45 (approval adjustment), divided by the number of patents the same permno received on the same issue date.
9. Convert to real dollars: value in millions = E[v|R] x market cap in dollars / 1,000,000 x 100 / CPI of the grant year (annual average of CPIAUCSL, base 1982-84 = 100).
10. Validate: merge with xi_real on patent_num. Report correlation of logs, Spearman rank correlation, median ratio ours/theirs, a scatter plot, and the 20 biggest mismatches.
11. Run a pilot on 2018 grants only and validate before running 2017-2024.
Output: data/processed/patent_values.csv with patent_num, permno, issue_date, R, sigma_eps, delta, ev, xi_own, xi_real.

## Step 2: Signal and backtest
Follows PROTOCOL.md, except the signal uses our estimates (xi_own) and not xi_real. This change is a deviation and must be logged in PROTOCOL.md; ask Franko before editing that file.
1. A patent enters the signal at the end of the month after its grant month. Nothing may enter before it was public.
2. Signal for firm i at month-end t = sum of xi_own of firm i's patents that entered in the 12 months ending at t, divided by firm i's market cap at t.
3. Firms with no patents in the window are excluded from the sort, not put in the bottom group.
4. Universe: CRSP share codes 10 or 11, exchange codes 1, 2 or 3, price at least $5 at month-end t.
5. Each month-end t, sort firms into deciles on the signal. Hold for month t+1. Rebalance monthly.
6. Long-short = top decile minus bottom decile. Value-weighted by market cap at t is the main result; equal-weighted is also reported.
7. Include delisting returns.
8. Period: monthly returns Jan 2018 to Dec 2024, or through the last full year of patent coverage if earlier. Data from 2017 feeds the first 12-month window.
9. Tests: average monthly return per decile and for long-short with Newey-West t-stats (6 lags); regression of long-short returns on FF5 plus momentum, where the result is the intercept (alpha) and its Newey-West t-stat; cumulative return chart.
10. Run the final test once. Anything after that is labeled exploratory. Planned exploratory tests, only after the main test is done:
   a. The same decile backtest using the authors' xi_real instead of xi_own.
   b. Rank-weighted long-short: each month, rank firms on the signal; weight = rank minus average rank; scale so long weights sum to +1 and short weights to -1. This uses signal strength without letting a few fat-tail firms dominate. Do NOT use (value - mean) / mean weights: patent values are fat-tailed, so a few firms would dominate and most firms would be shorted.

## Why the spanning test
Patent-heavy firms tend to be large, profitable growth firms, so the long-short return could just be exposure to known factors. Regressing long-short monthly returns on the Fama-French 5 factors (market, size, value, profitability, investment) plus momentum separates the two. Each slope shows how much the portfolio behaves like that factor. The intercept (alpha) is the return the factors cannot explain. A significant positive alpha means the patent signal is new information; alpha near zero means the factors span the strategy and the signal is redundant. This also decides whether Step 3 is worth building.

## Step 3: Live pipeline prototype (in scope as of 2026-12-06)
A small prototype, not a production system: a ~20-firm watchlist of large, frequent patent filers, matched to USPTO assignee-name variants by a hand-made table (standing in for the general name-matching problem). Pulls the most recent few weeks of grants for those assignees from the USPTO Open Data Portal API, values them with the Step 1 estimator (same delta, same approval adjustment) using current market cap from yfinance (labeled approximate — not CRSP), and ranks the watchlist into long/short/hold for this week. Output: `reports/step3_live_example.csv` plus `docs/step3_live_design.md` (design credited to Jannatul/Jami). No backtest, no trading, no performance claims — see docs/step3_live_design.md for limits and what a full version would need.

## Key equations (KPSS 2017, Section II.D)
- Eq 2: R_j = v_j + eps_j. R = 3-day idiosyncratic return, v = patent value as a share of the firm, eps = noise
- Assumptions: v_j ~ N+(0, sigma_v^2), a normal truncated at 0; eps_j ~ N(0, sigma_eps^2); both vary by firm-year (ft)
- Eq 5: delta = sigma_v^2 / (sigma_v^2 + sigma_eps^2), the signal-to-noise ratio
- Eq 4: E[v_j | R_j] = delta*R_j + sqrt(delta)*sigma_eps * phi(z) / (1 - Phi(z)), where z = -sqrt(delta)*R_j/sigma_eps, phi = standard normal pdf, Phi = standard normal cdf
- Volatility regression: log(R_fd^2) = gamma*I_fd + c*Z_fd + u_fd. R_fd = daily idiosyncratic return, I_fd = 1 on grant-window days, Z_fd = firm-year fixed effects and day-of-week controls
- In code, compute phi(z)/(1 - Phi(z)) as norm.pdf(z) / norm.sf(z) for numerical stability

## Resolved items
Source: KPSS replication kit, Code/FilterReturnsCreateFirmMeasures.do and Code/PatentValueCites.do
1. Window return: compounded, R = (1+r0)(1+r1)(1+r2) - 1, using market-adjusted daily returns; a missing daily return is set to 0.
2. Noise: sigma_eps = (daily volatility of the firm-year) x sqrt(3).
3. delta: a single constant for all firms and years, delta = 1 - exp(-0.0146289), about 0.0145. Use this constant for the replication. As an extra check, also re-estimate gamma on 2017-2024 with the volatility regression and report it next to 0.0146.
4. Approval adjustment: divide by (1 - 0.55) = 0.45. The published paper has a typo here.
5. Real dollars: value in millions = E[v|R] x market cap in dollars / 1,000,000 x 100 / CPI of the grant year, where CPI is the annual average of CPIAUCSL (base 1982-84 = 100).
6. Divide by the number of patents the same permno received on the same issue date.

## OPEN items
These must come from the paper or the authors' replication kit, never from memory. Quote the page or file when you resolve one.
1. Exact market adjustment of daily returns (paper footnote 8). Default until resolved: daily return minus vwretd.
2. Exact daily volatility computation: which days, whether grant-window days are excluded. Default until resolved: standard deviation of the firm-year's daily market-adjusted returns, EXCLUDING grant-window days. (History: first tried excluding, then switched to including all days because excluding was dropping ~74% of 2018 events, concentrated in the most prolific filers, since firms with near-weekly grants exclude most of the year's trading days this way. But a 2018 side-by-side showed excluding-with-a-low-minimum (see item 3) keeps nearly as many patents AND tracks KPSS's own numbers more closely: median ratio ours/theirs dropped from 1.075 to 1.039 (nominal) and 1.103 to 1.065 (real), for a very small correlation cost (0.9976 -> 0.9959). Reasoning: a grant-window day has slightly elevated variance from the patent news itself, which inflates sigma_eps and biases the value estimate up if included. Switched back to excluding.)
3. Minimum trading days required per firm-year. Default until resolved: at least 20 trading days (not 100 — a 100-day minimum combined with excluding grant-window days was the actual cause of the 74% drop above; 20 is low enough that near-weekly filers still clear it while grant-window days stay excluded). 2018 check: 104,718 patents kept at min=100/include-window vs. 104,843 at min=20/exclude-window — almost identical coverage, so the minimum itself was never the real constraint once window-exclusion was removed from the equation.

Known remaining differences vs. the authors' numbers (2018 check, min=20/exclude-window): our nominal values run about 4% higher on average (likely a market-cap timing or market-index convention difference) and our real (CPI-deflated) values run about 2.5% higher again on top of that (likely a CPI series or timing difference) — not yet tracked down to a specific cause.

## Rules
- Work on one step at a time. Do not start a step until Franko says so.
- Keep a running log for each step in docs/ (docs/step1_estimator_notes.md, docs/step2_backtest_notes.md): each resolved OPEN item with its source, each decision, and the results at each checkpoint.
- Code in src/ (estimator.py, signal.py, portfolios.py, backtest.py), tests in tests/
- Write tests on small fake data first, then run on real data
- No look-ahead: a test must check that a patent never enters the signal before the month after its grant month
- Never guess a method detail; mark it OPEN and ask
- Ask before changing PROTOCOL.md
- Explain changes in plain words
