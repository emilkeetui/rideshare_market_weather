# Session: 2026-12-13 â€” Uber vs Lyft storm competition: claim check

## Objective
User proposed a story (surge not all to drivers; Uber passes more; Lyft cheaper/smaller surge; multi-homers
move to Uber; Lyft longer waits) and asked whether it is accurate, adding numbers and tests.

## Changes Made
- docs/uber_lyft_storm_competition_evidence.md: new. Claim-by-claim verdicts using existing outputs only
  (pay_floor_wald_2021.csv, pay_floor_descriptives_2021.tex, pay_floor_dry_model_coefs_2021.csv,
  uber_lyft_vehicle_overlap tex, 2026-12-05 IO log). No new estimation.

## Findings
- Dry fares nearly equal (Lyft ~2% lower, untested); dry pay Lyft ~$2.2/trip lower (intercept, not per-mile/min rates).
- Storm fare premium smaller on Lyft ($3.5-6.6 on an $18 trip); pass-through pay/fare Uber 0.64-0.88, Lyft 0.24-0.42.
- Lyft relative trips fall AND relative waits rise -> supply-side, consistent with driver shift; not directly observed.
- Lyft loses rider share, so "competing for riders" is only partly right.

## Open Questions / Next Steps
- Stacked cross-platform Wald test; dry fare gap SEs; move 12-05 scratch scripts into code/analysis and re-run full year.

## Follow-up: platform trip counts and shares in heavy rain
- Scratchpad scripts platform_trips_rain.r, platform_busy_rain.r (PPML, zone^how + date FE). Appended section 8 to the doc.
- both_heavy: Uber trips +3% ns, Lyft -43%***, total -12.5%*; Uber engaged min +17%***, Lyft -25%*.
- cur_heavy: Uber +25%***, total +15%***. Ida night: Uber +2.9%, Lyft -46%, total -12%.
- Conclusion: lost Lyft trips are mostly not absorbed by Uber; supports Lyft driver supply falling, not riders switching.

## Full-year 2021 re-run (user said "yes")
- Branch platform-storm-trips-2021. New: code/build/build_platform_zone_hour_2021.py (DuckDB, 2.5 min, 4.55M rows),
  code/analysis/platform_storm_trips.r (PPML + share + wait-ratio; all and excl. Ida). Tables compile, no overfull.
- Fixed 2 bugs on first run: pct column recycled a scalar (ifelse -> if); etable keep needed "%heavy".
- Full year has only 16 heavy dates; Ida = 76% of both_heavy cells, Henri most of the rest.
- Robust: Lyft/Uber wait +0.34..+0.71 log; Lyft share falls. Henri: Uber absorbs Lyft loss (total flat). Ida: trips lost.
  Lyft engaged minutes fall only on Ida.
- Next: multi-year (2019-2026) rain hours for more storms; commit on user approval.

## Scoping 2019-2026 extension (no code run beyond read-only counts)
- Machine: 128 GB RAM, 16 cores (EPYC 7763), Z: 308 GB free. Raw HVFHV on disk 2020-04..2026-07 (76 files, 32 GB); 2019-02..2020-03 not downloaded (~8.9 GB).
- Heavy-rain storm days (>=40 heavy zone-hours) 2019-2026 from weather_zone_hour: ~33 vs 6 in 2021; both_heavy only 4 events (Henri, Ida, 2023-09-29, 2024-08-06).
- Compute is not the constraint; TLC floor rates by period, year-hardcoded build code, regime changes and weather gaps are.

## Summary saved; 2019-2026 plan made implementer-ready
- docs/uber_lyft_competition_summary_2021.md: results 1-4 with how each was tested (user request).
- 2019-02..2020-03 HVFHV downloaded (14 files). Phase 1 plan (.claude/plans/platform-storm-trips-2019-2026.md)
  revised for a Sonnet implementer: fixed rain6h overwrite risk, Juno filter, all-year DST hours, dq file is raw
  rows (no 2019), exact event/period formulas, NA handling, per-mile price ratios, 2021 reproduction test, stop rules.
- Not implemented (user: plan only).

---
**[COMPACTION NOTE — 2026-12-14T00:45:32Z]**  
Auto-compact triggered. Active plan: `platform-storm-trips-2019-2026.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---
