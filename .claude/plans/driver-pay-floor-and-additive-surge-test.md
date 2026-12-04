# Plan: Test how driver pay is set in storms (TLC floor vs. additive vs. multiplicative surge)

Written 2026-12-03. Implementer: a Sonnet session. Read this whole plan, then CLAUDE.md,
`.claude/rules/data-and-variables.md`, `.claude/rules/python-code-conventions.md`,
`.claude/rules/r-code-conventions.md`, and `.claude/rules/verification-and-quality.md`
before writing code.

---

## 1. Why we are doing this

The finding we are explaining comes from `code/analysis/driver_share_weather_bins.r`
(results are in `docs/proposal/columbia_postdoc_proposal.tex`):

- Under current-hour rain at the origin, fare and driver pay rise roughly one for one, so
  the driver share is flat.
- After ≥ 50 mm of rain at the origin over the previous 6 hours (hours t−6..t−1), the fare
  rises by a larger percentage than pay. The driver share falls 7–8 pp (θ = −0.083 for
  50–75 mm, −0.074 for ≥ 75 mm).

There are three candidate mechanisms, and this plan tests the first two directly:

| # | Mechanism | Prediction in the trip data |
|---|---|---|
| A | **TLC pay floor binds.** In storm hours the platform pays exactly the TLC per-trip minimum, which depends only on miles and minutes, while the fare surges. | In heavy-rain hours, many trips have `driver_pay` ≈ floor. The share of trips at the floor is higher than in dry hours. |
| B | **Additive driver surge.** Drivers get a fixed $ bonus per trip, while riders pay a percentage surge. | The storm premium in pay (pay above its dry-hour prediction) is roughly the same $ amount for short and long trips. The storm premium in fare grows with trip size. |
| C | **Wider markup or markdown** (a pricing choice) | This is the residual explanation if neither A nor B fits. We do not test it here. |

**Both signs are live.** Do not write code, comments, or notes that presume any of A, B, or
C is true, or that the share must fall. Report what the data show.

### The TLC floor (Rule §59B-24, adopted 2018-12-04, in force 2019-02-01)

```
floor = (0.631 × miles + 0.287 × minutes) / U        (non-WAV, in-city, unshared)
WAV:    0.818 per mile instead of 0.631
```

- U is the utilization rate. It is 0.58 industry-wide for the first 12 months.
- Rates were CPI-adjusted: +1.46% in Feb 2020, with no further change until 2022-03-01
  ($1.161/mi, $0.529/min).
- **2021 rates used here (derived, not read from a TLC notice):**
  - per mile = 0.631 / 0.58 × 1.0146 ≈ **$1.1038**
  - per minute = 0.287 / 0.58 × 1.0146 ≈ **$0.5021**
  - WAV per mile = 0.818 / 0.58 × 1.0146 ≈ $1.4309
- Cross-check: 1.161/1.053 = 1.1026 and 0.529/1.053 = 0.5024, which agrees within 0.1%.
- Put these in the build script as named constants, with this derivation and the
  source URLs in a comment:
  - https://www.nyc.gov/assets/tlc/downloads/pdf/driver_income_rules_12_04_2018.pdf
  - https://www.nyc.gov/mayors-office/news/2022/02/mayor-adams-delivers-raise-essential-gig-workers
- The floor applies **per trip** and is a minimum only. It is not a cap, and it does not
  require surge to be passed through to drivers.
- Company-specific U may have applied in 2021. Step 2 therefore finds the floor
  empirically and does not trust these constants blindly.

---

## 2. Pre-flight (do before any code)

1. Run `git status`. The current branch is `disaster-catalog`, and it has many uncommitted
   `.claude/` and `code/build/` changes unrelated to this task.
   - **Stop and ask the user** whether to commit those first.
   - Then propose a new branch `driver-pay-floor-test`. Do not create it until the user
     confirms.
2. Create the session log `.claude/logs/2026-12-03-driver-pay-floor-test.md` using the
   template in `.claude/rules/session-logging.md`. Append to it as you go.
3. Confirm that none of the output paths in §5 exist. If any exists, stop and ask.
4. Report the cost estimate to the user and wait for approval:
   - DuckDB scan of 3 monthly HVFHV files (about 0.45 GB each, 12 columns).
   - Expected: 5–15 min, peak RAM under 16 GB, outputs under 300 MB.

**Sample:** pickups in 2021-07-01 .. 2021-09-30. This covers Elsa (July), Henri
(21–22 Aug), and Ida (1–2 Sep), so the heavy-rain states have support.
- Months are a CLI argument (`--months 07,08,09` is the default).
- The full year (`--months 01,...,12`) may be run only after the user approves the
  Jul–Sep results.

---

## 3. Step 1 — Python build: `code/build/build_pay_floor_cells.py`

Model the script on `code/build/build_od_weather_cells.py`. Reuse its header style,
DuckDB streaming, `PLATFORM_MAP`, `FILTER_RULES_SQL` thresholds, the attrition table, and
the weather-lookup join (`build_weather_lookup()`, lines 72–94).
- Import from that module only if it has an `if __name__ == "__main__":` guard.
- Otherwise copy the pieces and note where they were copied from.
- Use the Python at `"Z:/ek559/nys_algal_bloom/NYS algal bloom/code2/Scripts/python.exe"`.

### 3.1 Read
Use these `READ_COLS`:
- the 10 columns in `build_od_weather_cells.py`
- plus `shared_match_flag` and `wav_match_flag`

Apply the same filters, including dropping Access-a-Ride trips and `driver_pay > 0`.
Write per-rule attrition to `output/sum/pay_floor_filter_attrition_2021.csv`.

### 3.2 Per-trip derived fields (in DuckDB)
- `minutes = trip_time / 60.0` (`trip_time` is in seconds).
- `floor_eligible`: PU zone ≠ 1, DO zone ∉ {1, 264, 265}, `shared_match_flag` ≠ 'Y',
  `wav_match_flag` ≠ 'Y'.
  - Zone 1 is EWR (New Jersey) and zone 265 is outside NYC. On those trips the out-of-city
    portion uses other rates, and we cannot split the miles.
  - Log counts of eligible and ineligible trips by platform.
- `floor = 1.1038 × trip_miles + 0.5021 × minutes`, for eligible trips only.
- `pay_floor_ratio = driver_pay / floor`.
- `at_floor`: `abs(driver_pay − floor) <= greatest(0.05, 0.01 × floor)`. The ±$0.05 band
  covers rounding to the cent; ±1% covers small rate uncertainty.
- `below_floor`: `driver_pay < floor − greatest(0.05, 0.01 × floor)`. A nonzero share is
  informative (for example hourly-pay arrangements or a different U). Report it; do not
  drop these trips.

### 3.3 Rain state at the origin (pickup hour, America/New_York)
Join two sources on PU zone and pickup hour:
- current-hour `precip_mm` from `clean_data/weather_zone_hour.parquet`
- `rain6h_mm` from `clean_data/rain6h_zone_hour_2021.parquet`, which has columns
  `zone_id` and `datetime_hour` (tz-aware)

Timestamp handling:
- TLC timestamps are naive local wall clock.
- Convert the lookup timestamps to naive wall clock by **dropping the tz label, not by
  converting to UTC**. This is the same method as `build_od_weather_cells.py`.
- Jul–Sep has no DST transition, but keep the comment.
- Trips with missing weather: drop them, count them, and assert they are under 2% (the
  same check as the R script).

Define `state` (mutually exclusive, in this order):

| state | rule |
|---|---|
| `both_heavy` | `precip_mm >= 25` and `rain6h_mm >= 50` |
| `cur_heavy` | `precip_mm >= 25` |
| `r6_heavy` | `rain6h_mm >= 50` |
| `dry` | `precip_mm < 0.1` and `rain6h_mm < 0.1` |
| `other` | everything else |

These cutoffs match bins already in `driver_share_weather_bins.r` (`25-40` and `ge40`
current-hour; `50-75` and `ge75` previous 6 h).

`ida_during`: pickup hour inside `windows.during` from `clean_data/ida_event_windows.json`
(17:00 1 Sep – 02:00 2 Sep EDT). **Read the window from the JSON. Do not hardcode Ida's
timing.**

### 3.4 Pass 1 — dry-hour prediction model (by platform)
Goal: predicted "normal" pay and fare for each trip, `pay_hat` and `fare_hat`.

- **Fit sample:** state = `dry`, floor-eligible, pickup date not in {2021-08-21,
  2021-08-22} (Henri, from CLAUDE.md) and outside the Ida `during` window. Draw a 2%
  Bernoulli sample from each month with a fixed seed (`USING SAMPLE 2 PERCENT (bernoulli,
  repeatable(20211203))`). Pool the months.
- **Model**, fitted separately for each platform with `numpy.linalg.lstsq` on dummies:
  ```
  y = b_mi × trip_miles + b_min × minutes + Σ_h γ_h 1[hour_of_week = h]      (168 dummies, no separate intercept)
  ```
  for y = `driver_pay` and y = `base_passenger_fare`. `hour_of_week` comes from the local
  pickup wall clock (0 = Monday 00:00).
- Write the coefficients to `output/sum/pay_floor_dry_model_coefs_2021.csv` with columns
  platform, outcome, term, estimate, n_fit, r2.
- Print `b_mi` and `b_min` for pay next to the floor rates. For these purposes the
  coefficients are fine anywhere ≥ the floor rates; record them in the session log.
- **Hat bins:** ventiles (20 bins) of `pay_hat` within each platform, cut points taken from
  the fit sample. Save the cut points in the same CSV (term = `ventile_cut_k`).

### 3.5 Pass 2 — per month: predict, collapse, write
For every kept trip, compute `pay_hat`, `fare_hat`, `resid_pay = driver_pay − pay_hat`,
`resid_fare = fare − fare_hat`, and `hat_bin` (1–20). Collapse three ways.

**(a) Cells** → `clean_data/pay_floor_cells_2021.parquet`
- Key: `platform, pu_zone_id, date, state, ida_during, hat_bin`.
- Sums:
  - over all trips in the cell: `n_trips`, `sum_pay`, `sum_fare`, `sum_driver_share`,
    `sum_pay_hat`, `sum_fare_hat`, `sum_resid_pay`, `sum_resid_fare`
  - over eligible trips only: `n_eligible`, `n_at_floor`, `n_below_floor`, `sum_floor`,
    `sum_log_pay_floor` (= Σ ln(pay/floor))
- Concatenate the months; the key is unique because `date` is in it. Assert key
  uniqueness.
- `date` is an Arrow date32. `pu_zone_id` is int32 and `platform` is a string.
- Write with `engine="pyarrow", index=False`. Print `df.dtypes` before writing, and
  validate row count, date range and zone count after writing.

**(b) Ratio histogram** → `output/sum/pay_floor_ratio_hist_2021.csv`
- Eligible trips only.
- Columns: `platform, state, ida_during, ratio_bin_lo, n_trips`.
- Bins of width 0.01 on [0.50, 3.00), plus underflow and overflow rows.

**(c) Hourly series around Ida** → `output/sum/pay_floor_hourly_2021.csv`
- `platform × datetime_hour`, citywide, for pickups 2021-08-25 00:00 .. 2021-09-09 00:00
  local.
- Columns: `n_trips`, `mean_fare`, `mean_pay`, `mean_driver_share`,
  `share_at_floor` (eligible), `mean_resid_pay`, `mean_resid_fare`.
- Write `datetime_hour` as an ISO string with offset, e.g. `2021-09-01T20:00:00-04:00`.

### 3.6 Built-in checks (print, assert where marked)
- Filtered trip count per month is in the 15–25M range. Assert it is above 5M.
- Median `driver_share` is between 0.6 and 0.9. Assert it is between 0.2 and 1.0.
- Median fare per mile in dry hours is a few dollars.
- **The floor mass point** (decision point, see §6):
  - For each platform, find the modal `pay_floor_ratio` bin among dry eligible trips in
    [0.80, 1.50].
  - Print the mode and the share of dry eligible trips with `at_floor`.
- The trip count in each state × platform, and the number of distinct dates in each heavy
  state. Expect few days. Print them, because they set how much the heavy-state estimates
  can be trusted.

---

## 4. Step 2 — R analysis: `code/analysis/driver_pay_floor_surge.r`

Use the header block from `r-code-conventions.md` and `source("code/analysis/fhv_reg.r")`
for `wrap_for_beamer()`. Run it with
`"C:/Program Files/R/R-4.6.1/bin/Rscript.exe" --vanilla code/analysis/driver_pay_floor_surge.r`.

### 4.1 Load
- `arrow::read_parquet("clean_data/pay_floor_cells_2021.parquet")`, then `str(df)`.
- Assert that `pu_zone_id` is integer and `date` is a Date (there is no POSIXct column in
  the cells).
- Build:
  - `month`, `dow`, `date_int`
  - cell means: `resid_pay`, `resid_fare`, `pay_hat`, `fare_hat`
  - `share_at_floor = n_at_floor / n_eligible` (only for cells with `n_eligible > 0`)
- Set `state` as a factor with levels `dry, other, cur_heavy, r6_heavy, both_heavy`.
- Run every model separately for **Uber** and **Lyft**. Via is descriptive only, because
  its trips are few and largely shared.

### 4.2 Table 1 — descriptive (`output/sum/pay_floor_descriptives_2021.tex`)
- Rows: platform × state, plus an `ida_during` row per platform.
- Columns:
  - trips, distinct dates
  - mean `driver_share`, mean pay/floor
  - share at floor, share below floor
  - mean `resid_pay` ($), mean `resid_fare` ($)
- Write it with `kableExtra` or plain `cat()` into a bare tabular, then call
  `wrap_for_beamer()`.

### 4.3 Test A — does the floor bind more in heavy rain?
```r
fml_floor <- share_at_floor ~ i(state, ref = "dry") | pu_zone_id + month + dow
```
- `weights = ~n_eligible`, `cluster = ~pu_zone_id + date_int`.
- Second column: same model with the outcome `log_pay_floor = sum_log_pay_floor / n_eligible`.
- **Interpretation:**
  - A positive `r6_heavy` coefficient on `share_at_floor`, together with a falling
    `log_pay_floor`, supports A.
  - If the floor share is low (a few %) in every state, the floor does not explain the
    share drop.

### 4.4 Test B — is the storm premium additive ($) or multiplicative (%)?
```r
fml_pay  <- resid_pay  ~ pay_hat  + i(state, ref = "dry") + i(state, pay_hat,  ref = "dry") | pu_zone_id + month + dow
fml_fare <- resid_fare ~ fare_hat + i(state, ref = "dry") + i(state, fare_hat, ref = "dry") | pu_zone_id + month + dow
```
- `weights = ~n_trips`, `cluster = ~pu_zone_id + date_int`.
- Keep `pay_hat` **uncentered** so the parameters read as follows:
  - `γ_s` (state level) = the $ premium that does not scale with trip size (**additive**).
  - `δ_s` (state × hat slope) = the premium per $ of normal pay (**multiplicative**; for
    example 0.3 means +30%).
- For each heavy state, report Wald tests of H0: δ_s = 0 (purely additive) and
  H0: γ_s = 0 (purely multiplicative).
  - Use `fixest::wald()` with a regex on the term names.
  - Put the p-values in the table footer or a separate CSV,
    `output/sum/pay_floor_wald_2021.csv`.
- **Interpretation:**
  - Pay with γ > 0, δ ≈ 0 and fare with δ > 0 supports B (additive driver surge,
    multiplicative rider surge).
  - Both pay and fare with δ > 0 of similar size means proportional pass-through.
  - Pay with γ ≈ 0 and δ ≈ 0 while fare rises means pay did not respond, which points
    back to A or C.
- Caveats for the table notes:
  - `pay_hat` is the cell mean within a ventile bin (a grouping estimator).
  - The dry model is fitted out of sample on dry hours, excluding Henri and Ida.

Tables:
- `output/reg/driver_pay_floor_surge_2021.tex` (+ `.rds`), with columns Uber pay | Uber
  fare | Lyft pay | Lyft fare | Uber floor share | Lyft floor share.
- Use `etable(..., tex = TRUE, signif.code = c("***"=0.01,"**"=0.05,"*"=0.10))`, then
  `wrap_for_beamer()`.
- The notes must state:
  - the floor rates and their derivation
  - the eligibility rules
  - the state definitions
  - that the reference state is dry
  - the two-way clustering by pickup zone and date
  - N cells and N trips
  - the months used
  - that this is not a DiD, so no event-study reference period applies

### 4.5 Figures (`output/fig/`, `theme_classic()`, no titles, 300 dpi)
1. `pay_floor_ratio_hist_2021.png`
   - Density of `pay_floor_ratio` from the histogram CSV, x from 0.8 to 2.5.
   - One panel per platform (Uber, Lyft), with lines for dry, cur_heavy, r6_heavy and
     ida_during.
   - A vertical line at 1.
2. `pay_premium_by_trip_size_2021.png`
   - Binned scatter: x = mean `pay_hat` by `hat_bin`, y = mean `resid_pay`.
   - Lines for dry, cur_heavy, r6_heavy and ida_during; one panel per platform.
   - A second row of panels does the same for fare (x = `fare_hat`, y = `resid_fare`).
   - **This is the key picture:** a flat storm line means an additive premium, a rising
     line means a multiplicative one.
3. `pay_floor_ida_hourly_2021.png`
   - Hourly series from the CSV: `share_at_floor`, `mean_resid_pay` and `mean_resid_fare`
     against local hour.
   - Shade the Ida `during` window, read from the JSON (parse with `tz = "America/New_York"`).

### 4.6 Spot check
Print one coefficient per model and check that the magnitude is plausible:
- a $ premium under about $30 per trip
- δ under about 2

Flag magnitudes, never signs.

---

## 5. Files

| Action | Path |
|---|---|
| new | `code/build/build_pay_floor_cells.py` |
| new | `code/analysis/driver_pay_floor_surge.r` |
| new output | `clean_data/pay_floor_cells_2021.parquet` |
| new output | `output/sum/pay_floor_filter_attrition_2021.csv`, `pay_floor_dry_model_coefs_2021.csv`, `pay_floor_ratio_hist_2021.csv`, `pay_floor_hourly_2021.csv`, `pay_floor_descriptives_2021.tex`, `pay_floor_wald_2021.csv` |
| new output | `output/reg/driver_pay_floor_surge_2021.tex` (+ `.rds`) |
| new output | `output/fig/pay_floor_ratio_hist_2021.png`, `pay_premium_by_trip_size_2021.png`, `pay_floor_ida_hourly_2021.png` |
| read only | `raw_data/hvfhv/fhvhv_tripdata_2021-0{7,8,9}.parquet`, `clean_data/weather_zone_hour.parquet`, `clean_data/rain6h_zone_hour_2021.parquet`, `clean_data/ida_event_windows.json` |

Do not modify any existing script or `clean_data/` file.

---

## 6. Decision points — stop and report to the user

1. **The floor mass point is not near 1.** Stop if, for Uber or Lyft, the modal dry
   `pay_floor_ratio` lies outside [0.97, 1.03], or there is no visible mass point.
   - Report the modal ratio. It implies a different U or rate; for example, a mode at 1.10
     implies U ≈ 0.53.
   - **Do not rescale the constants without approval.**
2. Fewer than 2 distinct dates in `r6_heavy` or `cur_heavy` for a platform. Report this
   and propose adding months.
3. A fix loop fails 3 times, row counts are implausible, or the weather match rate is
   below 98%.
4. A run will take more than 10 min, or any output is over 500 MB.

---

## 7. Verification (from `verification-and-quality.md`)

- Both scripts exit 0, and every file in §5 exists and is non-trivially non-zero.
- The cells key is unique, and there are no NaN values in `platform`, `pu_zone_id`,
  `date` or `state`.
- The R `str(df)` output is pasted into the session log.
- The `.tex` files contain no `\undefined` or `??`, and the stars legend is correct.
- The quality score is ≥ 80 for both scripts. Report the score.
- End-of-session log entry: what A and B show for Uber and Lyft, key magnitudes, open
  questions, and next steps. Possible next steps include running the full year, and
  repeating Test B within OD pair.

## 8. Final summary to the user (keep it short)
- For each platform: the share of trips at the floor in dry vs. r6_heavy vs. Ida hours.
- γ and δ for pay and fare in r6_heavy, with Wald p-values.
- One sentence on which of A, B or C the evidence favours. Say "inconclusive" if it is.
