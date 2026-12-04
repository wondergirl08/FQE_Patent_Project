# FQE Patent Project

## Project overview
Paper: Kogan, Papanikolaou, Seru and Stoffman (2017), "Technological Innovation, Resource Allocation, and Growth," Quarterly Journal of Economics 132(2). Often called KPSS.

Core idea: the dollar value of a patent can be measured from the stock market's reaction when the patent is granted. The firm's 3-day idiosyncratic return after the grant date is treated as patent value plus noise, and the patent value is filtered out using a signal-to-noise ratio.

This is an FQE (Baruch College club) Alternative Data Desk project with three steps:
1. Step 1, Estimator: replicate the KPSS method and produce our own dollar value for every patent granted 2017-2024. Validate against the authors' published values (xi_real).
2. Step 2, Backtest: build a monthly firm-level signal from our patent values and test a long-short decile strategy, including whether its alpha survives the Fama-French 5 factors plus momentum.
3. Step 3, Future work, NOT in the current deadline: a live pipeline that values new patents each week and trades on them.

Research question: does a firm's recent patent value predict its future stock returns after controlling for standard risk factors?

Main contribution: re-estimating KPSS patent values ourselves and testing whether the signal still predicts returns out of sample (2018-2024), years after the paper was published. A clean result either way is the finding.

Team: Franko owns the estimator, signal and backtest. Jami owns the data pipeline (WRDS pulls, patent-to-firm matching). Deadline is about one week: prefer simple, correct, tested code over completeness. Franko is learning as he goes: explain each change in plain words.

## Paths
- Code: this folder (GitHub clone of wondergirl08/FQE_Patent_Project)
- data/ is a link to Franko's Google Drive folder. Never commit anything in data/.
- Outputs: data/processed/ for intermediate files, reports/ for tables and charts, docs/ for step notes.

## Data we have
- data/KPSS_2025.csv: patent_num, issue_date, permno, xi_real (authors' value per patent, millions of real dollars), plus other columns
- data/Match_patent_permco_permno_2025.csv: patent_num, permco, permno. Use to check permno in the KPSS file.
- data/Match_patent_cpc_2025.csv: technology classes. Not used yet.

## Data still needed
From WRDS (Jami):
- CRSP daily stock file crsp.dsf, Jan 2017 to Dec 2024: permno, date, ret, prc, shrout (Step 1)
- CRSP daily market index crsp.dsi, Jan 2017 to Dec 2024: date, vwretd (Step 1)
- CRSP monthly stock file crsp.msf, Jan 2017 to Dec 2024: permno, permco, date, ret, retx, prc, shrout (Step 2)
- CRSP names crsp.msenames, all dates: permno, namedt, nameendt, shrcd, exchcd (Step 2 filters)
- CRSP delisting crsp.msedelist, Jan 2017 to Dec 2024: permno, dlstdt, dlret (Step 2)
- Optional: crsp.dsf and crsp.dsi for 2005, to also check the estimator on the paper's original sample
Free downloads (Franko):
- Fama-French 5 factors (2x3) and Momentum, monthly, Jan 2018 to Dec 2024, from Ken French's data library
- CPI (FRED series CPIAUCSL), to convert our values to real dollars matching xi_real

## Step 1: Estimator
1. Events: patents in KPSS_2025.csv granted 2017-2024 with a permno. Grant date = issue_date (grants happen on Tuesdays). Count patents per permno per grant date.
2. Join patents to CRSP daily on permno and date. Never match by company name.
3. Daily idiosyncratic return = firm ret minus market vwretd.
4. Event window: day 0 = the grant date, or the next trading day if the market was closed, plus the next 2 trading days. 3 trading days in total, no days before the grant. R = the idiosyncratic return over the window (whether summed or compounded is an OPEN item).
5. Noise level sigma_eps for each firm-year, from that firm's daily idiosyncratic returns in that year, scaled to the 3-day window. Exact procedure is an OPEN item.
6. Signal-to-noise delta from the volatility regression below. Mapping from gamma to delta is an OPEN item.
7. Expected patent value E[v|R] from equation 4, for each firm-grant-date event.
8. Dollar value per patent = E[v|R] x market cap at the close of the day before day 0 (abs(prc) x shrout x 1000, since shrout is in thousands) x approval adjustment (OPEN), divided by the number of patents the firm received that day.
9. Convert to real dollars with CPI, same base as xi_real (OPEN).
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

## Step 3: Future work (do not build now)
A live version: pull each Tuesday's new grants (USPTO Bulk Datasets API), match to firms, estimate each patent's value once its 3-day window closes, update the signal, rebalance monthly.

## Key equations (KPSS 2017, Section II.D)
- Eq 2: R_j = v_j + eps_j. R = 3-day idiosyncratic return, v = patent value as a share of the firm, eps = noise
- Assumptions: v_j ~ N+(0, sigma_v^2), a normal truncated at 0; eps_j ~ N(0, sigma_eps^2); both vary by firm-year (ft)
- Eq 5: delta = sigma_v^2 / (sigma_v^2 + sigma_eps^2), the signal-to-noise ratio
- Eq 4: E[v_j | R_j] = delta*R_j + sqrt(delta)*sigma_eps * phi(z) / (1 - Phi(z)), where z = -sqrt(delta)*R_j/sigma_eps, phi = standard normal pdf, Phi = standard normal cdf
- Volatility regression: log(R_fd^2) = gamma*I_fd + c*Z_fd + u_fd. R_fd = daily idiosyncratic return, I_fd = 1 on grant-window days, Z_fd = firm-year fixed effects and day-of-week controls
- In code, compute phi(z)/(1 - Phi(z)) as norm.pdf(z) / norm.sf(z) for numerical stability

## OPEN items
These must come from the paper or the authors' replication kit, never from memory. Quote the page or file when you resolve one.
1. Window return R: summed or compounded
2. Exact estimation of sigma_eps: which days, whether event days are excluded, how it is scaled to 3 days
3. Mapping from gamma to delta, and whether delta varies by year
4. Approval adjustment value
5. Deflator and base year used for xi_real
6. Minimum trading days required per firm-year

## Rules
- Work on one step at a time. Do not start a step until Franko says so.
- Keep a running log for each step in docs/ (docs/step1_estimator_notes.md, docs/step2_backtest_notes.md): each resolved OPEN item with its source, each decision, and the results at each checkpoint.
- Code in src/ (estimator.py, signal.py, portfolios.py, backtest.py), tests in tests/
- Write tests on small fake data first, then run on real data
- No look-ahead: a test must check that a patent never enters the signal before the month after its grant month
- Never guess a method detail; mark it OPEN and ask
- Ask before changing PROTOCOL.md
- Explain changes in plain words
