# Patent-Based Innovation Measures and Firm Returns

Replication of the Kogan, Papanikolaou, Seru and Stoffman (2017, *QJE*) patent valuation method on 2017-2024 data, an out-of-sample long-short backtest, and a proposed design for a live version.

## Notation

| Symbol | Meaning | Code column |
|---|---|---|
| $\xi^{\text{own}}$ | Our estimated patent value, real (CPI-deflated) dollars | `xi_own` |
| $\xi^{\text{own}}_{\text{nom}}$ | Our estimated patent value, nominal dollars | `xi_own_nominal` |
| $\xi^{\text{KPSS}}$ | Authors' published patent value, real dollars | `xi_real` |
| $\xi^{\text{KPSS}}_{\text{nom}}$ | Authors' published patent value, nominal dollars | `xi_nominal` |
| $R$ | 3-day market-adjusted window return around the grant | `R` |
| $\sigma_\varepsilon$ | Firm-year noise (idiosyncratic daily volatility, scaled to 3 days) | `sigma_eps` |
| $\delta$ | Signal-to-noise ratio, a constant ($1 - e^{-0.0146289}$) | `delta` |

## Key results

**Step 1 — Estimator.** 877,009 of 880,124 patents granted 2017-2024 were valued (99.6%). $\xi^{\text{own}}$ correlates with the authors' published $\xi^{\text{KPSS}}$ at **0.995** (log correlation), and at **0.996** on a check against the authors' own 2005 sample period.

![Our values vs. the authors' values, 2017-2024](reports/xi_nominal_scatter.png)

**Step 2 — Backtest.** Sorting firms into deciles on the patent-value signal and going long the top decile / short the bottom, Jan 2018-Dec 2024:

| | Monthly return | Newey-West t |
|---|---|---|
| Raw long-short (value-weighted) | 0.54% | 1.19 |
| FF5 + momentum alpha | **+0.60%** | **2.14** |
| Same test, $\xi^{\text{KPSS}}$ (alpha) | +1.01% | **3.04** |

![Long-short cumulative return, value-weighted, our values](reports/long_short_cumulative_xi_own_value.png)

**In one sentence:** there is evidence of a significant alpha out of sample, before trading costs — the raw spread alone isn't significant because the portfolio is tilted against momentum, and that tilt has to be controlled for before the signal's own return shows up.

**EXPLORATORY** (not the frozen main result): weighting every eligible firm by its signal rank instead of a hard top/bottom-decile cutoff gives a *more* significant raw spread (t=1.93) but a slightly *weaker* alpha (t=1.81) — same story, same direction, a bit diluted by including the middle of the universe. See `docs/step2_backtest_notes.md`.

## Methodology

- **Step 1, Estimator** (`src/estimator.py`): 3-day market-adjusted stock return starting on the grant date (grant day plus the next 2 trading days); a truncated-normal Bayesian filter (equation 4) separates patent value from noise, using a fixed signal-to-noise ratio delta = 1 - exp(-0.0146289); dollar value = filtered value x market cap the day before the grant, divided by an approval adjustment of 0.45 (this is $\xi^{\text{own}}_{\text{nom}}$); converted to real dollars with CPI to get $\xi^{\text{own}}$.
- **Step 2, Backtest** (`src/signal.py`, `src/portfolios.py`, `src/backtest.py`): a patent enters the firm-level signal at the end of the month after its grant; the signal is the trailing 12-month sum of patent values divided by market cap; universe is CRSP common stocks on NYSE/AMEX/Nasdaq, price >= \$5; monthly decile sorts, both value- and equal-weighted; Newey-West t-statistics (6 lags); spanning regression on the Fama-French 5 factors plus momentum.
- **Step 3, Live pipeline** (proposed design, not built): each Tuesday, pull new grants from the USPTO Bulk Datasets API, match patents to public firms by assignee name, measure the 3-day stock reaction, value them with the Step 1 estimator, update the firm signal, and rebalance monthly. The main open challenge is matching newly granted patents to the right public firm from assignee name alone, without the benefit of the authors' pre-built permno links.

## Validation

- Simulation tests confirm the estimator is **unbiased on average** when the true signal-to-noise ratio matches the constant used in the pipeline, even though any single estimate is individually noisy (see `docs/step1_estimator_notes.md`).
- The backtest followed a protocol frozen *before* any results were seen, run once, with every departure from it logged and dated — see [`PROTOCOL.md`](PROTOCOL.md) and its Deviations section.
- Known difference: $\xi^{\text{own}}_{\text{nom}}$ runs about 4% higher than $\xi^{\text{KPSS}}_{\text{nom}}$, a gap not yet fully explained (see `docs/step1_estimator_notes.md`).

## Limitations

- Results are **before trading costs**.
- The backtest covers only **84 months** (Jan 2018-Dec 2024).
- The headline alpha t-stat of **2.14 is borderline significant**, not overwhelming.
- **Equal-weighted results are weaker** than value-weighted, suggesting the effect leans on larger, more liquid names.

## How to run

```
.
├── src/        estimator.py, signal.py, portfolios.py, backtest.py, pull_wrds.py
├── tests/      pytest suite (fake-data unit and simulation tests)
├── docs/       running notes for each step, with full decision logs
├── reports/    charts and validation tables
└── data/       NOT included — see below
```

1. `pip install -r requirements.txt`
2. Get the data (see below) into `data/FQE_Patent_Project/`.
3. Run Step 1: `python3 -c "from src.estimator import run_estimator; run_estimator(2017, 2024, out_path='data/processed/patent_values.csv')"`
4. Run Step 2 with `src/backtest.py`'s `run_backtest` (see `docs/step2_backtest_notes.md` for the exact call used for the main result).
5. Run the tests: `pytest tests/`
6. For Step 3, copy `.env.example` to `.env` and add your own free USPTO Open Data Portal API key.

**CRSP data was accessed through WRDS and is not included in this repository.** `data/` is git-ignored; see `CLAUDE.md` for the exact file list this code expects.

## Team

- **Franko Marku** — patent value estimator, signal construction, backtest and factor regressions.
- **Jannatul Jami** — WRDS data pipeline (CRSP daily stock data for 2005 and 2017-2024, daily market index, monthly stock files, name histories, delisting data), repository setup and initial data notebook, patent-to-firm matching, and the Step 3 live pipeline design.

## References

- Kogan, L., Papanikolaou, D., Seru, A., and Stoffman, N. (2017). "Technological Innovation, Resource Allocation, and Growth." *Quarterly Journal of Economics*, 132(2), 665-712. [Paper](https://academic.oup.com/qje/article/132/2/665/3076284)
- Authors' [replication kit](https://github.com/KPSS2017/Technological-Innovation-Resource-Allocation-and-Growth-Replication-Kit) and [extended data](https://github.com/KPSS2017/Technological-Innovation-Resource-Allocation-and-Growth-Extended-Data) (`KPSS_2025.csv`).
