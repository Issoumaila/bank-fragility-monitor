# Decisions

## 1. Source code in `src/`
- **Decision:** the package `bfm` lives in `src/bfm/`, not at the repository root.
- **Why:** with this layout, Python can only import `bfm` once the project is installed
  (`pip install -e .`). The smoke test in CI therefore checks that the packaging works,
  not just that a folder happens to sit in the current directory.
- **Alternative rejected:** a flat layout (`bfm/` at the root). Simpler, but tests can pass
  locally even when `pyproject.toml` is broken.

## 2. Data kept out of Git
- **Decision:** everything under `data/` is ignored by Git; only the empty folder
  `data/raw/` is kept, through a `.gitkeep` file.
- **Why:** Call Reports bulk files weigh several GB over 25 years, GitHub rejects files above
  100 MB, and the data is public and can be downloaded again from the FFIEC. Git versions
  code, not data: the README documents how to rebuild `data/` from the source.
- **Alternative rejected:** committing the files, or Git LFS. Both bloat the repository and
  add nothing, since the source is public. Later, the raw zone moves to S3.

## Data notes (Call Reports)

Observed on the bulk files of 2022-12-31 and 2023-03-31 (tab-delimited, one file per schedule).

1. **IDRSSD:** the permanent identifier assigned by the Federal Reserve to each institution.
   It is the join key across schedules, quarters and other sources (FDIC, NIC). Names are not
   used as keys: they change with mergers and rebranding, and are not unique.
2. **Second row of each file:** a plain-English description of each column
   (e.g. `TOTAL ASSETS`), not a bank. It must be dropped on load, or it becomes a fake
   bank with text values. Descriptions are truncated and abbreviated, so every code is
   confirmed in the MDRM dictionary, not by keyword search.
3. **RCFD vs RCON:** `RCFD` = consolidated bank (domestic and foreign offices), reported by
   FFIEC 031 filers; `RCON` = domestic offices, reported by FFIEC 041/051 filers. Each bank
   fills one or the other for a given item: at 2022-12-31, 83 banks report total assets in
   `RCFD2170` and 4,673 in `RCON2170` (4,756 in total). SVB filed form 031, so its total
   assets are in `RCFD2170`. The loader takes `RCFD`, and falls back to `RCON` when empty.
4. **"(1 of 2)" files:** some schedules have too many columns for a single file and are split
   into parts (RCB, RCO, RCRII in 4 parts...). All parts share `IDRSSD` and are joined on it.
5. **Units:** amounts are in thousands of U.S. dollars; counts (e.g. number of accounts) are
   in units. Mixing them is the main trap, e.g. the USD 250,000 insurance limit is `250`.
6. **Total assets and uninsured deposits:** total assets = `RCFD2170` / `RCON2170`.
   Estimated uninsured deposits = `RCON5597` (Schedule RC-O), reported only by banks with
   USD 1 billion or more in assets: 923 of 4,756 banks at 2022-12-31. For the others,
   `uninsured_deposits_proxy = RCONF051 - threshold * RCONF052`, with a threshold of 100
   (thousand USD) up to 2009-Q2 and 250 from 2009-Q3 (see section 6). It overstates uninsured
   deposits, since some accounts are insured beyond the threshold (joint and retirement
   accounts).
7. **SVB in Q1 2023:** SVB (IDRSSD 802866) is in the 2022-12-31 panel of reporters, with its
   report filed on 2023-02-16, but absent at 2023-03-31: it failed on 2023-03-10 and never
   filed. A failed bank disappears from the data, so failures must come from the FDIC
   failed-bank list and count as positive cases in the model. The filing date also shows
   that its Q4 2022 figures were public before the failure.

## 3. Duplicates fail loudly
- **Decision:** a schedule file with the same IDRSSD twice stops the load with an error.
- **Why:** a duplicate means I don't know which value is right. Silently keeping the first
  row would bury a data-quality issue in every downstream metric, so the loader fails loudly;
  once I know the cause, the resolution becomes an explicit, documented rule. Same principle
  as in audit: anomalies are escalated, not quietly fixed.
- **Alternative rejected:** `drop_duplicates()`, which hides the problem instead of solving it.

## 4. Excluded schedules
- **Excluded schedules:** NARR, RIE and RCG contain free-text fields; tabs typed inside the
  text break the tab-delimited format. A full scan of 103 quarters (2001-2026) found 4
  unreadable files: RIE (2004-06-30, 2010-06-30, 2013-12-31) and RCG (2006-12-31). No module
  uses these schedules, so they are excluded whole. Trade-off: all quarters of RIE and RCG
  are dropped for 4 bad files; if a module ever needs them, unreadable rows must be repaired
  one by one instead. Any other unreadable file still fails, with its name in the error.

## 5. Filer count and the 2012 thrift break
- **Number of filers:** 8,857 banks (2001-Q1) to 4,267 (2026-Q3), about -52%.
- **Break in 2012-Q1:** +588 filers (6,789 to 7,377), most likely savings associations moving
  from the Thrift Financial Report to the Call Report after the OTS was abolished (to confirm
  in the FFIEC instructions). Filer counts are not comparable across this break, and these
  institutions have no Call Report history before 2012.

## 6. Coverage audit (2001-Q1 to 2026-Q3)
- **Reconciliation:** the panel has 675,265 bank-quarters, exactly the sum of filers in the
  load manifest.
- **Verdicts:** all 16 catalog variables verified. Uninsured deposits (RCON5597): about 22% of
  banks, those with USD 1 billion or more in assets. CET1 from 2015-Q1 for almost all banks
  (see 10); CRE nonfarm nonresidential from 2007-Q1.
- **RCFD before RCON:** at 2026-Q3, 81 banks report loans both ways (consolidated and domestic
  offices), 54-55 report HTM / AFS totals both ways. Taking RCON first would understate the
  largest banks silently. One bank (IDRSSD 6057323) fills both total-assets codes, with equal
  values.
- **Definition change:** RC-O deposit-size items (F049-F052) used a USD 100,000 threshold for
  non-retirement accounts, then USD 250,000. The data dates the switch at 2009-Q3: the number
  of accounts above the threshold falls from 9.05 million (2009-06-30) to 2.62 million
  (2009-09-30), -71% in one quarter, while the amount falls only about 25%. Consistent with
  the FDIC instructions (USD 100,000 in March 2009, USD 250,000 in December 2010). Good
  coverage does not mean a stable definition.

## 7. dbt tests: data errors vs risk signals

dbt (DuckDB adapter) builds `stg_bank_quarter` (view) and `fact_bank_quarter` (table) from the
panel, with 10 data tests run by `dbt build --project-dir dbt --profiles-dir dbt`.

- **Errors block, warnings report.** Structural tests (unique / not null key) and impossible
  accounting cases fail the build; suspicious but possible cases only warn.
- **Deposits above total assets (131 bank-quarters, 65 banks):** every case has negative total
  equity, so these are book-insolvent banks, not data errors. 2009-2011: credit losses.
  2022-2025: unrealized AFS losses larger than equity while CET1 stayed positive (e.g. IDRSSD
  373601 at 2022-09-30: AFS loss -274 M USD, equity -32 M, CET1 +203 M), the SVB mechanism.
  The test now only flags deposits above assets with non-negative equity (blocking, 0 rows),
  and the signal is kept as `is_book_insolvent` in `fact_bank_quarter`.
- **Uninsured above domestic deposits (32 rows, warn, 5% tolerance):** a few institutions with
  almost no domestic deposits (Banco Popular N.A. 2002-2005, Mizuho Corporate Bank (USA) 2008,
  Wells Fargo Bank Ltd. 2016-2019), amounts below USD 1 billion. Likely deposits held outside
  domestic offices; not verified. `uninsured_share` must be read with care for such entities.
- **No total-assets gap:** every filing bank reports total assets over 2001-2026.

## 8. Liquidity stress (step 7)

Two marts built on `fact_bank_quarter`: `mart_liquidity` (indicators per bank-quarter) and
`mart_liquidity_stress` (each bank-quarter under each withdrawal scenario). The full build now
runs 20 data tests (24 PASS, 1 WARN: the 32 rows of section 7).

- **Uninsured deposits.** RCON5597 when reported (banks with USD 1 billion or more in
  assets), otherwise the proxy F051 - threshold x F052, with the threshold in force that
  quarter (see 6). The source is kept in `uninsured_source`; reported and proxy figures
  are never compared with each other (different banks, different measures).
- **Unknown is not zero.** The proxy is NULL when F051 or F052 is missing: DuckDB's
  GREATEST ignores NULLs and would have returned 0, i.e. a perfectly covered bank.
  Missing cash and securities are set to 0 (not reported means none held); checked at
  2022-12-31 on the banks with zero securities failing `svb_day1`: all report 0
  explicitly, none is missing.
- **Available liquidity** = cash + all securities at fair value, HTM included: to meet
  withdrawals, securities must be sold at market. This overstates true HQLA (pledged
  securities counted) and understates funding capacity (loans pledgeable to the FHLBs or
  the discount window are ignored), so loan-heavy banks look weaker than they are.
- **Scenarios are data** (`seeds/withdrawal_scenarios.csv`): illustrative assumptions, not
  regulatory run-off rates. One-shot test: no time horizon, no new funding, no loan sales.
- **Findings at 2022-12-31.** SVB (IDRSSD 802866): 93.9% of domestic deposits uninsured
  (99.6th percentile of 923 reporting banks), coverage 0.76 (59th percentile). It survives
  the `severe` scenario and fails `full_run` (USD 48 billion short). Coverage below 1 is the
  norm (537 of 923 reporting banks), so no single ratio flags fragility: SVB stood out on
  funding concentration, not on liquidity. The 73 banks failing `svb_day1` are mostly
  loan-heavy (cash plus securities below 15% of assets).

## 9. Treasury curve (step 8)

- **Source:** daily Constant Maturity Treasury (CMT) par yields from FRED (DGS1MO to DGS30,
  11 maturities), in percent. The file is downloaded by hand in a browser: FRED resets
  connections from scripts (PowerShell, curl). Automated runs (step 11) will use the FRED API.
- **One curve per Call Report date:** the last curve on or before the report date, with at least
  8 maturities, no more than 7 days earlier, or the build fails. 30 of 103 dates use an earlier
  curve (weekends; Good Fridays such as 2002-03-29, when every value is empty). 1,131 points:
  the 1-month yield starts in 2001-Q3, so the first two curves have 10 maturities.
- **Nelson-Siegel-Svensson fit:** profile least squares (grid over tau1 and tau2, ordinary least
  squares for the betas), with tau2 >= 1.5 x tau1. No optimizer, no local minimum, deterministic.
  Fit error: median 2.3 bp, maximum 7.1 bp (2008-09-30, then 2001-2002: fast cuts at the short
  end). NSS is fitted to par yields; zero-coupon yields are then bootstrapped (below).
- **The 20-year point:** since its reissuance in May 2020 the 20-year yield trades above the
  smooth curve (median +16 bp, above both its neighbours at 17 of 26 quarter-ends). Kept in
  the fit, it pulled the 10-year error to +12 bp at 2022-09-30. It is left out from 2020-06-30
  and its gap is kept in `gap_20y_bp`. Excluding it at all dates was tried first and rejected:
  the fitted curve then sagged between 10 and 30 years (2.94% at 20 years against 4.75%
  observed at 2002-09-30, a 181 bp gap), an error invisible in the fit statistics because it
  lies between fitted points.
- **Zero-coupon curve:** bootstrapped every 6 months from 0.5 to 30 years on the NSS par curve
  (each semiannual par bond priced at 1), discount factors log-linear in between (flat
  forward), no extrapolation beyond 30 years. Using par yields as zero yields was measured
  and rejected: zero minus par yield has a median of 1.0 / 5.0 / 15.8 bp at 5 / 10 / 30 years,
  up to 8 / 19 / 57 bp on steep curves, and turns slightly negative on inverted curves (down
  to -11 bp at 30 years). A test reprices all 60 par bonds at 1 (to 1e-12).

## 10. Interest-rate risk: data (step 9)

- **Maturity buckets:** RC-B Memorandum item 2, 14 items added to the catalog. 2.a (A549-A554):
  Treasury, agency, municipal and other non-mortgage debt; 2.b (A555-A560): pass-throughs
  backed by first-lien 1-4 family residential mortgages; 2.c (A561-A562): other MBS (CMOs,
  REMICs) by expected weighted average life. Fixed-rate securities are bucketed by remaining
  contractual maturity, floating-rate ones by next repricing date. HTM is reported at
  amortized cost and AFS at fair value: the buckets are carrying amounts. A248 (debt
  securities with one year or less) is a subtotal and is not loaded.
- **Coverage:** every bucket is populated from 2001-Q1, 100% of banks over the last 8
  quarters, FFIEC 051 filers included. No bank fills both the RCFD and RCON code of a bucket.
- **Reconciliation:** the sum of the 14 buckets equals HTM amortized cost plus AFS fair value
  to within 0.1% from 2018 (ratio 0.999-1.000), and 97.9-99.7% before. The pre-2018 gap is
  equity securities, counted in AFS but not in the buckets, until ASU 2016-01 moved them out
  of RC-B. System total: USD 6.23 trillion at 2021-12-31, 5.87 trillion at 2022-12-31.
- **Known limitation:** a 30-year mortgage pool sits in "over 15 years" by contractual
  maturity although it amortizes and prepays; it cannot be valued as a 20-year bond.
- **Capital:** tier 1 capital (RCFD/RCON 8274, then RCFA/RCOA 8274) is populated at every
  quarter 2001-2026, with no gap at the Basel III code change. CET1 is reported by about
  0.4% of banks in 2014 (early adopters) and by all banks from 2015-Q1: its first quarter
  (2014-Q1) said nothing about its coverage. Comparisons across banks before 2015 use tier 1.


## 11. Interest-rate risk: model and 2022 backtest (step 9)

- **Revaluation:** each RC-B bucket is valued as one representative security
  (`src/bfm/alm/assumptions.yaml`): bullet bonds priced at par on the current curve at the
  bucket's mid maturity (20 years for "over 15"); residential pass-throughs as level-pay pools
  with a constant 6% CPR (25 years remaining for "over 15"); CMOs as bullets at 2 and 6 years.
  Parallel shocks shift continuously compounded zero rates. A bank with no bucket reported
  gets an unknown loss, not zero (`min_count=1`).
- **Shocks:** portfolio value change at 2021-12-31 of -5.8% / -11.0% / -15.7% for +100 / +200 /
  +300 bp (USD -979 billion at +300 bp on USD 6.23 trillion): duration about 5.5, with
  convexity. Late 2021 is the most exposed date: largest portfolio and highest sensitivity.
- **Backtest on 2022:** end-2021 portfolios aged one year and revalued from the actual
  2021-12-31 curve to the actual 2022-12-31 curve (securities within one year mature), compared
  with the reported change in fair value minus amortized cost (AFS + HTM), on 4,738 banks
  filing at both dates. Model USD -771 billion, reported -611 billion (ratio 1.26); rank
  correlation across banks, per unit of securities, 0.62. SVB: model -17.5, reported -16.6.
- **The gap is in the benchmark, not spread across banks:** the ratio is 1.12 / 1.02 / 1.10 for
  banks under USD 1 / 1-10 / 10-100 billion of assets (1.08 together, 4,703 banks), and 1.33 for
  the 35 banks above USD 100 billion, which hold 77% of securities. Reported unrealized losses
  leave out losses realized on sales, losses frozen at transfers from AFS to HTM, and fair
  value hedge adjustments, all concentrated in the largest banks. Hypotheses, not verified
  bank by bank.
- **Decision: no calibration.** Fitting the CPR or bucket maturities to a ratio of 1 would fit
  the model to an incomplete benchmark. Known biases left as they are: securities priced at
  par on the current curve (understates losses on low-coupon holdings), constant CPR (no
  extension risk), mid-bucket maturities (callable municipal bonds are shorter than stated).


## 12. Interest-rate risk: losses against capital (step 9)

- **Measure:** loss on securities under each shock divided by tier 1 capital, the only
  regulatory capital measure populated at every quarter 2001-2026. A missing or non-positive
  tier 1 gives an unknown ratio, not an infinite or negative one; the join validates one
  balance-sheet row per bank-quarter.
- **What it means:** an economic, mark-to-market loss compared with regulatory capital that does
  not include it. HTM losses never reach capital, and most banks excluded AFS losses from
  regulatory capital (AOCI opt-out). The loss becomes real only if the securities are sold, for
  instance to meet withdrawals: this is where the liquidity and rate modules meet.
- **Findings at 2021-12-31 (4,887 banks):** median loss of 11.5% / 22.0% / 31.4% of tier 1 for
  +100 / +200 / +300 bp. At +300 bp, 1,530 banks lose more than half of tier 1 and 314 (6.4%,
  USD 1.2 trillion of assets) lose all of it. SVB: 0.52 / 0.995 / 1.43 times tier 1, at the
  98th percentile for every shock.
- **SVB on both modules:** 99.6th percentile of uninsured deposit share among banks reporting
  RCON5597 (2022-12-31, section 8) and 98th percentile of rate loss against capital
  (2021-12-31). Neither measure alone singles it out; together they do.


## 13. Market risk: DV01, duration and historical VaR (step 10)

- **DV01 and effective duration:** revaluation at -1 and +1 bp (parallel, zero rates), half the
  difference. System at 2021-12-31: USD 3.79 billion per bp, duration 6.08 (5.8 on average over
  +100 bp in section 11: convexity). At 2026-09-30: USD 2.64 billion per bp, duration 4.60.
- **Historical VaR / ES:** every past quarterly change of the zero curve (60 maturities,
  absolute changes) applied to the curve and portfolios of the valuation date, full
  revaluation of each bucket. Only changes ending on or before that date: no look-ahead.
  Quarterly horizon, static portfolio. VaR 99% = smallest loss with at most 1% of scenarios
  above it; ES 97.5% = mean loss in the worst 2.5%.
- **Findings:** at 2021-12-31 (83 scenarios), system VaR 99% USD 292 billion (4.7%), ES 97.5%
  284 billion, worst quarter 2004-Q2; SVB VaR USD 6.3 billion. At 2026-09-30 (102 scenarios),
  VaR 232 billion (4.0%), worst quarter 2022-Q1.
- **Limit:** with 83-102 scenarios, VaR 99% is the single worst observation and ES 97.5% the
  mean of the three worst, hence ES below VaR here. A history that never saw a 2022 cannot
  price one: parametric and Monte Carlo VaR (next) and stress scenarios (section 11) complement it.


## 14. Market risk: yield-curve PCA and parametric VaR (step 10)

- **PCA:** principal components of the quarterly changes of the zero curve (60 maturities), with
  changes up to the valuation date only. At 2021-12-31: level 88.2%, slope 9.5%, curvature 1.4%
  of the variance (99.1% together); same shapes at 2026-09-30. Signs are fixed so that loadings
  sum to a positive number. Three factors replace a 60 x 60 covariance estimated on 83 points.
- **Delta-normal VaR / ES:** each bucket's sensitivity to each factor by a +/-1 bp move along
  the factor, full revaluation; factors independent and normal, mean zero. VaR 99% = 2.326
  sigma, ES 97.5% = 2.338 sigma (the reason ES 97.5% replaced VaR 99% at a similar level).
- **Findings at 2021-12-31:** system VaR 99% USD 410 billion (6.6%), against 292 billion (4.7%)
  for historical VaR; SVB 8.7 against 6.3 billion. At 2026-09-30: 290 billion (5.1%).
- **Why parametric is higher here:** quarterly rate changes over 2001-2021 are asymmetric. Losses
  have a skewness of -0.78; the largest gains (rate cuts: USD 595 billion in 2008-Q4, 495 in
  2020-Q1) are about twice the largest losses (292 in 2004-Q2). The normal law gives rises the
  size of past cuts. 2.326 x the historical standard deviation is 420 billion, close to the
  parametric figure. Neither method is conservative by construction.


## 15. Market risk: Monte Carlo VaR and the decomposition of the three methods (step 10)

- **Monte Carlo:** 10,000 normal draws of the three PCA factors (fixed seed 2026, reproducible),
  each turned into a full curve and revalued bucket by bucket. Valuation is vectorized (the
  interpolation weights do not depend on the scenario) and tested equal to the scenario-by-
  scenario valuation to 1e-10. Banks are processed in blocks of 500 to limit memory.
- **Same draws, three lines:** on the same 10,000 draws, the linear loss (factor sensitivities)
  and the full revaluation are both computed, so each gap isolates one assumption.
- **Findings at 2021-12-31 (VaR 99%):** parametric formula 410 billion, Monte Carlo linear 412
  (+0.6%: sampling error), Monte Carlo full revaluation 389 (-5.6%: convexity), historical 292.
  At 2026-09-30: 290, 291, 278 (-4.6%), against 232 historical. SVB: 8.3 billion (Monte Carlo)
  against 8.7 (parametric) and 6.3 (historical) at 2021-12-31.
- **Decomposition of the 118 billion gap between parametric and historical VaR at 2021-12-31:**
  about 23 billion of convexity, 3 of sampling noise and 97 of distribution shape (asymmetric,
  non-normal rate changes, section 14).
- **Limit:** pools have a constant CPR, hence positive convexity; real MBS have negative
  convexity when rates rise (extension), so the convexity gain is likely overstated for
  MBS-heavy portfolios.


## 16. Market risk: backtest of the three VaR methods (step 10)

- **Design:** for each of 82 quarters from 2006-03-31 to 2026-06-30, system VaR 99% by the three
  methods with history up to that date only, against the loss of the next quarter on the
  portfolio held at the date (static, hypothetical P&L). Kupiec proportion-of-failures test,
  chi-square with 1 degree of freedom (p-value through erfc, no scipy).
- **Results:** historical 1 exceedance (expected 0.8; Kupiec p-value 0.85), in 2022-Q1: loss USD
  324 billion against a VaR of 292 set at 2021-12-31. Parametric and Monte Carlo: none
  (p-value 0.20). The parametric VaR that looked too high in section 14 is the one that held.
- **2022 was persistent, not extreme:** next-quarter losses of 324, 232 and 290 billion from the
  VaRs of 2021-Q4, 2022-Q1 and 2022-Q2 (the last at 96% of the historical VaR), about 850
  billion in three quarters. A one-quarter VaR treats quarters as independent; a hiking cycle
  is not. Multi-quarter stress scenarios (section 11) cover what the VaR cannot.
- **Limit:** with 82 quarterly observations at 1%, the Kupiec test has almost no power: it
  rejects neither 0 nor 1 exceedance and cannot rank the methods. It only rules out grossly
  wrong models. Regulatory backtests use daily VaR over 250 days for that reason.
