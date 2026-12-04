# Plan: Test B (additive vs multiplicative storm premium) within origin–destination pairs

Written 2026-12-03. Implementer: a Sonnet session. Before writing code, read:
- this plan;
- `.claude/plans/driver-pay-floor-and-additive-surge-test.md` (the parent plan; §4.4 defines Test B);
- `code/build/build_pay_floor_cells.py` and `code/analysis/driver_pay_floor_surge.r` (the code
  you will extend);
- `.claude/logs/2026-12-03-driver-pay-floor-test.md` (the zone-level results).

Work on branch `driver-pay-floor-test`. Never `cd` into a subfolder in a tool call; run
everything from the project root.

---

## 1. Why

Test B at the zone level (Jul–Sep 2021, previous 6 h rain ≥ 50 mm = `r6_heavy`) found:

| r6_heavy | γ ($, additive) | δ (per $ of normal) |
|---|---|---|
| Uber pay | 4.80 | 0.19 |
| Uber fare | 1.72 | 0.57 |
| Lyft pay | 1.89 | 0.08 |
| Lyft fare | −0.57 | 0.50 |

Here δ (the multiplicative part) is identified by comparing short and long trips. Short and
long trips go to different places, for example airports and outer boroughs. Two problems
follow:

1. **Route-specific misprediction.** The dry-hour model (`pay_hat`, `fare_hat`) uses only
   miles, minutes and hour-of-week. If it mispredicts some routes, for example airport runs,
   and heavy-rain hours carry a different route mix, the error can look like δ or γ.
   **Fix:** an OD-pair fixed effect, which compares the same route across rain states.
2. **Storm-slowed trips.** `pay_hat` uses each trip's realized minutes. Storms slow traffic,
   so part of what the platform pays for a slow storm trip is counted as "normal" pay rather
   than premium. **Fix:** an ex-ante normal pay, computed from the route's typical dry-hour
   miles and minutes, which does not move with storm traffic. Report the premium both ways.
   The gap between them is the pay that comes from longer trip times.

**Both signs are live.** The within-OD results may confirm, weaken or reverse the zone-level
pattern. Do not write code, comments or notes that presume B holds.

**Out of scope:** the full year, log specifications, Test A within OD, and Via (descriptive
only, as before).

---

## 2. Pre-flight (do before writing code)

1. Run `git status`. The pay-floor work on `driver-pay-floor-test` is uncommitted.
   **Stop and ask the user** whether to commit it first. Do not commit without a yes.
2. Append a section `## Test B within OD (plan: driver-pay-test-b-within-od-pair.md)` to
   `.claude/logs/2026-12-03-driver-pay-floor-test.md`, and log as you go.
3. Confirm that none of the new output paths in §7 exist. If any exists, stop and ask.
4. Report the cost and wait for approval:
   - DuckDB runs two passes over the 3 Jul–Sep HVFHV files (about 0.4 GB each). The existing
     zone build took 384 s, so expect 10–15 min. Peak RAM is under 16 GB.
   - The output size is unknown until the count step in §3.4. That step decides the cell key.

---

## 3. Step 1 — Python build

### 3.1 Minimal edits to `code/build/build_pay_floor_cells.py`
These add columns but must not change any existing output. Do **not** re-run the zone build.
- In `prepare_month()`, add `DOLocationID::INTEGER AS do_zone_id` to the `t` CTE that creates
  `trips`. It is then carried into `trips2` by `SELECT *`.
- In `build_scored()`, add `do_zone_id`, `how` and `minutes` to the explicit column list of the
  final `SELECT` (check first; `minutes` is already listed). Do not add them to any
  `collapse_month()` query. `collapse_month()` uses explicit select lists with `GROUP BY ALL`,
  so the zone cells are unaffected.
- Add `load_models(csv_path) -> dict`, which rebuilds the `models` dict that `fit_dry_model()`
  returns, from `output/sum/pay_floor_dry_model_coefs_2021.csv`:
  - `models[plat]["driver_pay"]` and `models[plat]["fare"]` are numpy arrays of length 170, in
    the order `miles, minutes, how_0 … how_167`.
  - `models[plat]["cuts"]` holds the 19 values with `term = ventile_cut_1 … ventile_cut_19`
    (`outcome = "pay_hat"`), in order.
  - Assert the lengths and that there are no NaN values.
- **Check the edit** (do not refit the model): assert that `load_models()` returns exactly the
  CSV's coefficients. Then assert that `pay_hat` for 5 hand-made Uber and Lyft trips
  (platform, miles, minutes, how), computed through `build_scored()` on a tiny registered
  `trips2` table, matches a direct calculation from the CSV.

### 3.2 New script `code/build/build_pay_floor_od_cells.py`
- Use the header block from `python-code-conventions.md`.
- Import `prepare_month`, `build_lookup`, `ida_during_naive`, `build_scored`, `load_models` and
  the constants from `build_pay_floor_cells`.
- **Reuse the zone build's dry model. Do not refit.** This keeps `pay_hat` and `hat_bin`
  identical across the zone and OD analyses.
- CLI: `--months 07,08,09` (default), `--count-only`, `--force`.
- Timezones are as in the zone build: naive local wall clock, with a comment saying so.

### 3.3 Pass 1 — per month: dry route means and the support set
After `prepare_month()`, run two DuckDB queries on `trips2` and accumulate the results across
months in pandas.

**(a) Dry route sums.** Use trips that are `state = 'dry'`, floor-eligible, not `ida_during`,
and not on the Henri dates. These are the same exclusions as the dry fit sample, but with no
sampling. Group by:
- `platform, pu_zone_id, do_zone_id, hod_block, weekend`, where
  - `hod_block = hour(pu_ts) // 4` (values 0–5);
  - `weekend = isodow(pu_ts) >= 6`.
- Sums: `n`, `sum_miles`, `sum_minutes`.

After all months, sum the months and compute `mean_miles` and `mean_minutes`. These are
poolable across months, so use means, not medians.

**Fallback:** where `n < 20`, use the platform × OD means pooled over all blocks. Where that
pooled `n` is also under 20, the route has no ex-ante normal: leave it NULL. Those trips get
NULL ex-ante fields and count in `n_trips` but not `n_exante`. Log how many trips this affects.

**(b) Support set.** The distinct `(platform, pu_zone_id, do_zone_id)` with at least one trip
in `state IN ('cur_heavy', 'r6_heavy', 'both_heavy')` or with `ida_during`. Only these routes
can identify a within-route storm contrast. Take the union over months.

### 3.4 Count step (`--count-only`) — run this first, then stop
Using August (`--months 08`) and the pass-1 support set built from **all three months**, count
the distinct keys among support-OD trips under two candidate keys:
- **K1:** `platform, pu_zone_id, do_zone_id, date, state, ida_during, hat_bin`
- **K2:** `platform, pu_zone_id, do_zone_id, date, state, ida_during` (no `hat_bin`)

Report:
- the K1 and K2 counts, × 3 as the Jul–Sep projection;
- the number of support ODs by platform;
- the share of all heavy-state and `ida_during` trips that fall on support ODs (this is 100% by
  construction; assert it);
- the share of **dry** trips that fall on support ODs.

**Decision rule** (record it in the log):
- If the projected K1 count is ≤ 12M (Uber + Lyft + Via), use K1.
- Otherwise, if the projected K2 count is ≤ 12M, use K2. `pay_hat` is then the cell mean over
  all ventiles, which is coarser. Say so in the table notes.
- Otherwise, **stop and ask the user.**

### 3.5 Pass 2 — per month: score, collapse, write
For each month, run `prepare_month()`, then `build_scored(con, models)`. Then:
- Keep only trips on support ODs (inner join to the registered support set).
- Join the dry route means on `platform, pu_zone_id, do_zone_id, hod_block, weekend`, falling
  back to the pooled platform × OD means. Compute:
  ```
  pay_exante  = pay_mi  × mean_miles + pay_min  × mean_minutes + g_pay[how]
  fare_exante = fare_mi × mean_miles + fare_min × mean_minutes + g_fare[how]
  ```
  using the same per-platform slopes and hour-of-week gammas as `pay_hat`. Then
  `resid_pay_exante = driver_pay − pay_exante`, and likewise for fare.
- Collapse to the chosen key with these sums:
  - `n_trips`, `sum_pay`, `sum_fare`, `sum_pay_hat`, `sum_fare_hat`, `sum_resid_pay`,
    `sum_resid_fare`, `sum_minutes`, `sum_miles`;
  - over trips with ex-ante fields only: `n_exante`, `sum_pay_exante`, `sum_fare_exante`,
    `sum_resid_pay_exante`, `sum_resid_fare_exante`.
- Write one file per month to `clean_data/pay_floor_od_cells_2021/cells_2021-MM.parquet`, as
  `build_od_weather_cells.py` does. Skip months that already exist unless `--force` is given.
- Types: `pu_zone_id` and `do_zone_id` int32, `date` date32, `platform` and `state` string,
  `ida_during` bool, `hat_bin` int32 (K1 only). Use `engine="pyarrow", index=False`. Print
  `df.dtypes` before writing.
- Per-month checks:
  - assert the key is unique and has no NaN;
  - assert `sum(n_trips)` equals the number of support-OD trips counted before the collapse;
  - print rows, MB, date range and the number of OD pairs;
  - print the share of trips with ex-ante fields.

### 3.6 Built-in checks after all months
- **Storm slowdown (descriptive):** mean `minutes / mean_minutes` by platform × state. A value
  above 1 in heavy states means slower trips. Report the number; do not assert a direction.
- **Time pay:** mean `(pay_hat − pay_exante)` by platform × state, in dollars. This is the part
  of pay that comes from longer realized trip times.

---

## 4. Step 2 — R analysis: `code/analysis/driver_pay_floor_surge_od.r`

Use the header block from `r-code-conventions.md` and `source("code/analysis/fhv_reg.r")`. Run
it with
`"C:/Program Files/R/R-4.6.1/bin/Rscript.exe" --vanilla code/analysis/driver_pay_floor_surge_od.r`.

**Memory discipline:**
- Read the per-month files with `arrow::open_dataset()`, filter to one platform, then
  `collect()`. Fit, keep the model, `rm()` the data and `gc()` before the next platform.
- Use `lean = TRUE` in every `feols()`. Do not use `fwl_batched.r`: it supports only factor bins,
  not the continuous `state × pay_hat` interactions needed here.
- Run `str()` on the first collected frame and assert `pu_zone_id` and `do_zone_id` are
  integer and `date` is a Date.

**Derived columns:**
- `month`, `dow`, `date_int` as in `driver_pay_floor_surge.r`;
- `od_id = pu_zone_id * 1000L + do_zone_id`;
- the cell means `resid_pay`, `resid_fare`, `pay_hat`, `fare_hat`, and (where `n_exante > 0`)
  `resid_pay_exante`, `resid_fare_exante`, `pay_exante`, `fare_exante`;
- `state` as a factor with levels `dry, other, cur_heavy, r6_heavy, both_heavy`.

### 4.1 Models (Uber and Lyft separately)
```r
fml_b1_pay  <- resid_pay  ~ pay_hat  + i(state, ref = "dry") + i(state, pay_hat,  ref = "dry") | pu_zone_id + month + dow
fml_b2_pay  <- resid_pay  ~ pay_hat  + i(state, ref = "dry") + i(state, pay_hat,  ref = "dry") | od_id + month + dow
fml_b3_pay  <- resid_pay_exante ~ pay_exante + i(state, ref = "dry") + i(state, pay_exante, ref = "dry") | od_id + month + dow
```
Write the matching `_fare` formulas with `resid_fare`/`fare_hat` and
`resid_fare_exante`/`fare_exante`.

- **B1, a sample check:** the zone-level spec on the support-OD sample. It shows how much
  restricting to support routes alone moves the estimates.
- **B2, the main result:** within OD, normal pay from realized miles and minutes.
- **B3:** within OD, ex-ante normal pay. Here δ is identified only from differences between
  routes and time blocks. The premium includes pay for storm-slowed trips.

All models use `weights = ~n_trips` (B3: `~n_exante`, on cells with `n_exante > 0`),
`cluster = ~pu_zone_id + date_int`, and `lean = TRUE`.

### 4.2 Comparison to the zone-level results (decision point)
- Load `output/reg/driver_pay_floor_surge_2021.rds`.
- For `r6_heavy`, `cur_heavy` and `both_heavy`, write γ and δ from zone, B1, B2 and B3, with
  their SEs, to `output/sum/pay_floor_od_vs_zone_2021.csv` (columns: model, platform, outcome,
  state, term, estimate, se).
- **Stop and report** if B1's r6_heavy γ or δ for pay differs from the zone estimate by a
  factor outside [0.5, 2] or changes sign. That would mean restricting to support routes alone
  changes the sample materially, and B2 cannot be read against the zone result.
- Differences between B1 and B2 are the finding. **Do not stop on those.**

### 4.3 Wald tests
For B2 and B3, for each heavy state, run Wald tests of H0: δ_s = 0 and H0: γ_s = 0. Reuse the
`wald(..., keep = ..., print = FALSE)` loop from `driver_pay_floor_surge.r`. Write the results to
`output/sum/pay_floor_od_wald_2021.csv` with the same columns plus a `spec` column.

### 4.4 Table: `output/reg/driver_pay_floor_surge_od_2021.tex` (+ `.rds`)
- Eight columns: B2 Uber pay | B2 Uber fare | B2 Lyft pay | B2 Lyft fare | B3, the same four.
- Use `etable(..., tex = TRUE, signif.code = c("***"=0.01,"**"=0.05,"*"=0.10))`, then
  `wrap_for_beamer()`. Add `headers` for the spec, the outcome and the platform.
- B1 goes in the comparison CSV only, not the table.
- **Notes must state:**
  - this is not a DiD, so no event-study reference period applies;
  - the OD-pair FE and the support-OD restriction (routes with at least one heavy-state or Ida
    trip in Jul–Sep), with N support ODs by platform;
  - the key used (K1 or K2), and for K2 that normal pay is the cell mean;
  - the definition of ex-ante normal pay (dry-hour route means of miles and minutes by
    4-hour block × weekend, falling back to all blocks, n ≥ 20) and that the B3 premium
    includes pay for storm-slowed trips;
  - the state definitions, the reference state (dry), and the two-way clustering by pickup
    zone and pickup date;
  - the excluded weather-gap hours (copy the sentence from `driver_pay_floor_surge.r`);
  - N cells and N trips by platform, and the months.
- Avoid raw `_` and `&` in the notes. Use words, as the existing notes do.

### 4.5 Figure: `output/fig/pay_premium_by_trip_size_od_2021.png`
The within-route version of the key picture.
- For each platform × OD, compute the trip-weighted mean `resid_pay` over dry cells: `od_dry`.
- Within-route premium = cell `resid_pay − od_dry`. Drop cells whose OD has no dry cells.
- Plot the trip-weighted mean within-route premium against the mean `pay_hat`, by `hat_bin`
  (with K2, use 20 trip-weighted quantile bins of `pay_hat`). Draw lines for dry, cur_heavy,
  r6_heavy and ida_during.
- Add a second row of panels for fare. Use `facet_grid(outcome ~ platform, scales = "free")`,
  `theme_classic()`, no title, 300 dpi, the same size as `pay_premium_by_trip_size_2021.png`.

### 4.6 Spot check
- Print r6_heavy γ and δ for B2 and B3.
- Flag `|γ| > $30` or `|δ| > 2` as implausible magnitudes. Never flag a sign.

---

## 5. Decision points — stop and report to the user

1. The user has not answered the commit question in §2.1.
2. The count step's projected cells exceed 12M under both K1 and K2.
3. `load_models()` does not reproduce the CSV coefficients, or `pay_hat` on the hand-made trips
   differs.
4. More than 10% of support-OD trips lack ex-ante fields.
5. B1 differs from the zone estimate by more than a factor of 2, or changes sign (§4.2).
6. The R fit runs out of memory. Report the per-platform row count and propose K2 or a coarser
   key; do not improvise a sampling scheme.
7. A fix loop fails 3 times, or a run takes more than 15 min.

---

## 6. Verification

- Both scripts exit 0. Every file in §7 exists and is non-trivially non-zero.
- The zone outputs are unchanged: compare the size and modification time of
  `clean_data/pay_floor_cells_2021.parquet` before and after.
- The cell keys are unique, with no NaN in key columns. `sum(n_trips)` equals the support-OD
  trip count in each month.
- The `.tex` file contains no `\undefined` or `??`, and the stars legend is correct.
- Quality score ≥ 80 for both new scripts. Report it.
- End-of-session log entry: the B2 and B3 γ and δ for r6_heavy, with Wald p-values, next to the
  zone values; the storm slowdown and time-pay numbers; open questions.

## 7. Files

| Action | Path |
|---|---|
| edit (§3.1, adds columns only) | `code/build/build_pay_floor_cells.py` |
| new | `code/build/build_pay_floor_od_cells.py` |
| new | `code/analysis/driver_pay_floor_surge_od.r` |
| new output | `clean_data/pay_floor_od_cells_2021/cells_2021-{07,08,09}.parquet` |
| new output | `output/sum/pay_floor_od_vs_zone_2021.csv`, `output/sum/pay_floor_od_wald_2021.csv` |
| new output | `output/reg/driver_pay_floor_surge_od_2021.tex` (+ `.rds`) |
| new output | `output/fig/pay_premium_by_trip_size_od_2021.png` |
| read only | `raw_data/hvfhv/fhvhv_tripdata_2021-0{7,8,9}.parquet`, `output/sum/pay_floor_dry_model_coefs_2021.csv`, `output/reg/driver_pay_floor_surge_2021.rds`, the weather lookups and `ida_event_windows.json` |

## 8. Final summary to the user (keep it short)
- r6_heavy γ and δ for pay and fare, for zone, B2 and B3, side by side, with Wald p-values.
- How much of the pay premium is time pay (B2 vs B3).
- One sentence: does the within-route evidence strengthen, weaken or reverse the zone-level
  reading of B? Say "inconclusive" if it is.
