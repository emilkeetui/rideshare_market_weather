# Plan: tlc-uber-lyft-vehicle-overlap — share of HVFHV drivers on both Uber and Lyft, 2019–2026

## Context
The user asked how many drivers, and what share, worked on both Uber and Lyft from 2019 to 2026.
The HVFHV trip records have no driver ID (`.claude/rules/data-and-variables.md:77-79`), so the
answer has to come from TLC's published aggregate counts using inclusion–exclusion.
Both source files are **already downloaded** by `code/build/download_tlc_aggregates.py`
(accessed 2026-10-02, 4.6 MB total). **No new download is needed, and the hook is unchanged.**

- `raw_data/hvfhv/tlc_aggregates/fhv_base_aggregate_report_2v9c-2k7f.csv` has
  company-level pseudo-base rows (`base_license_number` ∈ UBER/LYFT/VIA/JUNO) with
  `unique_dispatched_vehicles` and `total_dispatched_trips` by year × month. Coverage:
  Uber/Lyft 2015-09 → 2026-05; Via → 2021-10; Juno → 2019-11.
- `raw_data/hvfhv/tlc_aggregates/tlc_industry_indicators_v6kb-cqej.csv`, rows with
  `license_class == "FHV - High Volume"`, has `unique_vehicles`, `unique_drivers` and
  `trips_per_day` for the whole industry by `month_year`, 2015-01 → 2026-05.

Spot check for 2021-09: U + L + V = 56,493 + 43,051 + 1,665 = 101,209, compared with 64,572 industry
unique vehicles. That gives an excess of ≈ 36.6k, so roughly 55–57% of vehicles appear on both apps.

## Estimand and identification
Unit: **vehicles**, not drivers. Company rows report only vehicles. The industry file
reports both, with unique_drivers/unique_vehicles ≈ 1.02, which I'll report as context.
For month m, let T be industry unique vehicles and E = U + L + V + J − T, the excess
count from vehicles dispatched by more than one company. Each vehicle contributes (k − 1) to E,
where k is the number of companies that dispatched it. This gives sharp bounds on O = |Uber ∩ Lyft|:

- Upper bound: O ≤ E (all multi-company vehicles are Uber–Lyft only)
- Lower bound: O ≥ max(0, E − V − J) (every Via/Juno vehicle also on another app)
- After Via exits (2021-11+) the two bounds coincide: **O = U + L − T exactly**

Shares reported per month:
`O / (U + L − O)` (share of the Uber∪Lyft fleet on both), `O / U` (share of Uber
vehicles also on Lyft), `O / L` (share of Lyft vehicles also on Uber), plus the bounds for each.

Not identified, so not estimated: the share of vehicles that were **ever** on both apps
during 2019–2026. Monthly unions cannot be chained. This will be stated in the output notes.

## Steps
0. **Git:** branch `driver-pay-floor-test` has uncommitted work (pay-floor scripts and
   outputs, catalog edits). Ask whether to commit first, then create branch
   `tlc-multiapp-overlap`.
1. Copy this plan to `.claude/plans/tlc-uber-lyft-vehicle-overlap.md`; create the session log
   `.claude/logs/2026-12-04-tlc-multiapp-overlap.md`.
2. **New `code/build/build_multiapp_overlap.py`** (Python, header block per conventions):
   - Read both CSVs (small, so read them in full). Keep company rows for UBER/LYFT/VIA/JUNO,
     pivot to wide by `YYYY-MM` (missing company-month → 0 vehicles), merge to HV indicators
     on `month_year`.
   - Window: 2019-01 → 2026-05 (latest month available).
   - Compute E, O_lo, O_hi, O_point (= O_hi when V = J = 0), and the three shares with bounds.
   - **Consistency gate (assert):** Σ company `total_dispatched_trips` versus
     `trips_per_day × days_in_month` within ±2% every month. Spot check 2021-09:
     14.886M vs 14.883M. Months that fail are flagged in a column rather than dropped.
     A failure means the two files count different universes and the inclusion–exclusion is invalid.
   - Also assert T ≤ U + L + V + J and T ≥ max(U, L) every month.
   - Write `clean_data/tlc_multiapp_overlap_monthly.parquet` (~89 rows, `engine="pyarrow"`,
     `index=False`); check it does not exist first; print dtypes; validate the row count and date range.
3. **New `code/analysis/multiapp_overlap.r`** (R, `arrow::read_parquet`, ggplot2):
   - Figure `output/fig/uber_lyft_vehicle_overlap_2019_2026.png`: monthly overlap share
     (shaded bound band before 2021-11, line after), with the Ida month (2021-09) and the COVID trough marked.
   - Table `output/sum/uber_lyft_vehicle_overlap_2019_2026.tex`: annual means of U, L,
     T, O and the three shares (bounds where they differ). Notes state vehicle units, the
     bounds logic, the sources with dataset IDs and access date, and the "ever-on-both not identified" caveat.
4. Run both scripts; verify; append decisions and results to the session log.

## Reused code
- `code/build/download_tlc_aggregates.py` (already run; not re-run)
- Header and parquet-write conventions from existing `code/build/*.py`; Python venv path from CLAUDE.md.

## Verification
- `python.exe code/build/build_multiapp_overlap.py` exits 0; the parquet exists; 89 rows
  (2019-01..2026-05); no NaN in U, L, T, O.
- Trip-consistency gate passes in all (or explicitly listed) months.
- 2021-09 row reproduces the hand check (E ≈ 36.6k).
- Post-2021-11 rows have O_lo == O_hi.
- Shares lie in [0, 1]; O ≤ min(U, L).
- R script exits 0; the .png and .tex exist; the .tex compiles without `??`.

## Caveats to carry into notes
- Vehicle overlap ≠ driver overlap. One driver using two cars, or two drivers sharing one car
  across apps, would push the estimate in opposite directions. The industry drivers/vehicles
  ratio (~1.02) suggests these effects are small.
- TLC aggregates depend on what bases submit. TLC flags them as not guaranteed complete.
- A monthly share is a lower bound on any longer-horizon "ever on both" share.
