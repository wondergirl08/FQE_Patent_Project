# Step 3 — live pipeline prototype

Design credited to Jannatul (Jami). This is a small prototype, not a production system: a forward-looking snapshot on a ~20-firm watchlist, separate from the frozen Step 2 test, making no performance claims. See `CLAUDE.md`'s "Step 3" for the one-paragraph summary and `src/live.py` for the code.

## What it does

1. Pulls the trailing 12 months of granted utility patents for each of ~20 large, frequent-filing US companies from the USPTO Open Data Portal API.
2. Pulls daily adjusted-close prices (yfinance) for those tickers plus the S&P 500 as the market benchmark, and current shares outstanding.
3. Values each patent whose 3-day window has already closed with the exact Step 1 estimator (`src.estimator.expected_value`, same `DELTA_CONST`, same `APPROVAL_ADJ`) — market cap for each patent is the closing price the day before its window starts, times *current* shares outstanding (approximate: not point-in-time). Patents too recent for their window to have closed are listed separately, not valued.
4. Builds each firm's signal the same way as Step 2: sum of patent values over the window, divided by *current* market cap (price today x shares today).
5. Ranks the watchlist on that signal ratio; top quarter -> long, bottom quarter -> short, the rest -> hold. The long/short call is based on the ratio, not on the raw dollar figures, for the same reason Step 2 ranks on the signal, not on dollar totals.
6. Saves the table to `reports/step3_live_example.csv`.

## The USPTO API, confirmed by trial and error

Official docs for this endpoint render as a JS app that tools here couldn't scrape, so these were confirmed empirically against the live API with a real key:

- `POST https://api.uspto.gov/api/v1/patent/applications/search`, header `X-API-KEY`.
- Body: `{"q": "applicationMetaData.firstApplicantName:\"<name>\"", "filters": [...], "rangeFilters": [{"field": "applicationMetaData.grantDate", "valueFrom": "...", "valueTo": "..."}], "pagination": {"offset": N, "limit": N}}`.
- Filters needed: status = `"Patented Case"` (otherwise pending applications leak in) and type = `"Utility"` (otherwise Design/Plant patents, a different grant-number series, get mixed in).
- **Page size is not a fixed limit.** The API returns 413 depending on how much prosecution-history data the records in a given page happen to carry (some pages are multiple MB), not on a fixed row count — the same page size (even 75) sometimes works and sometimes doesn't. `fetch_grants_for_name` handles this by halving the page size on a 413 and retrying, down to a floor of 5. A full 20-company run takes roughly 500 sequential calls and 15-30 minutes because of this.

## The matching problem: Johnson & Johnson as a worked example

The watchlist matches tickers to USPTO assignee names by hand — one name per ticker, standing in for the general patent-to-firm matching problem. Checking that table against the live API found one clear failure: searching just `"Johnson & Johnson"` returns 67 utility patents over the trailing year, but a quick check of known J&J subsidiaries found **DePuy Synthes alone has 84** — more than the parent name caught by itself. J&J, like many conglomerates, files most of its patents under brand subsidiaries, not the parent name. The watchlist now carries five variants for JNJ (`Johnson & Johnson`, `Johnson & Johnson Vision Care, Inc.`, `Janssen Pharmaceuticals`, `Ethicon`, `DePuy Synthes`) instead of one — and even that list is almost certainly still incomplete (J&J has more subsidiaries than these five). This is exactly the general problem a real version would need to solve properly (see "What a full version needs" below); the watchlist's one-name-per-ticker design is a deliberate simplification, not a solved problem.

## Known limits

- **20 firms, hand-picked.** Not a systematic universe; chosen because they're large and patent frequently, which also makes them an extreme test case (see the dollar-value caveat below).
- **Matching is a hand-made table**, checked once against the live API (the J&J case above), not independently verified beyond that.
- **Prices and shares are from yfinance, not CRSP.** No delisting handling, no point-in-time share counts (current shares stand in for a historical count), and no guarantee of the same adjustment conventions CRSP uses.
- **Market cap for ranking is today's, not point-in-time**, by design for a live snapshot — this differs from Step 2, where market cap is always as-of the signal date.
- **No backtest.** This is a single snapshot of "what would this week's call look like," not a tested strategy. It makes no claim that trading on this signal would have worked historically.

## Caveat: dollar figures are approximate, and scale with noise and market cap

The per-patent and per-firm dollar figures in the output table (`total_value_approx_usd`, `current_market_cap_approx_usd`) can look large for this watchlist — multi-billion-dollar totals are common. Two things explain that, both worth understanding rather than treating as a red flag:

1. **Equation 4's value floor scales with the firm's noise level.** Even for a patent with a negative 3-day return, the model never assigns zero value — the posterior mean has a built-in floor tied to the firm's `sigma_eps`. A more volatile firm has a higher floor. Multiplied by a market cap in the trillions, that floor alone is worth billions of dollars.
2. **This watchlist is a deliberately extreme test case**: large, volatile, frequent filers. NVDA, for example, patents on about 48 of the last 52 Tuesdays, so excluding every grant-window day from its noise estimate leaves only ~114-126 "normal" days out of a year — thin enough that a single real outlier day (NVDA had a +26.75% single-day market-adjusted move on 2026-11-23) measurably moves the noise estimate (sigma_eps 6.04% with that day in the sample, 4.17% without it). That's a milder version of the same near-weekly-filer problem Step 1/Step 2 already found and fixed (CLAUDE.md OPEN item #2/#3) — here it doesn't trip the 20-day minimum, but it still makes the noise estimate, and therefore the value floor, less stable for the heaviest filers.

Checked against real data for the same unit (nominal dollars) and the same company's most recent, most extreme year: NVDA's live-prototype median per-patent value (**$3.41B**) lands right next to NVDA's own real 2024 `xi_nominal` median from `KPSS_2025.csv` (**$3.17B**), and well under its real 2024 max (**$16.66B**). So the scale, while large, is not out of line with what the same methodology produces on real data for the same extreme kind of company — it's a property of applying this estimator to mega-cap, high-volatility, frequent filers, not a coding error. The estimator and its constants were not changed to produce this result.

## What a full version would need

- A real patent-to-firm matching pipeline (fuzzy matching across assignee-name variants and known subsidiaries, ideally cross-checked against a maintained corporate-structure database), not a hand-made 20-row table.
- CRSP-quality price, shares, and delisting data, or an equivalent paid data source, if this were ever to inform real trading decisions.
- Point-in-time market cap and point-in-time share counts, not current-day stand-ins.
- A proper backtest of this exact live-signal construction (not just Step 2's frozen test) before any claim about whether trading on it would work.
- A decision, informed by the caveat above, about whether the estimator's constants (or the minimum-trading-days rule) need adjustment for the specific case of extremely volatile, frequent-filing mega-caps — not attempted here, since changing the estimator wasn't in scope for this prototype.
