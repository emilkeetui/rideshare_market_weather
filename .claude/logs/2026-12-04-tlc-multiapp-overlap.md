# Session: 2026-12-04 — Uber/Lyft multi-app overlap from TLC aggregates

## Objective
Estimate how many, and what share of, HVFHV drivers worked on both Uber and Lyft between 2019 and 2026.
Plan: `.claude/plans/tlc-uber-lyft-vehicle-overlap.md`.

## Key context
- The HVFHV trip records have no driver ID, so the estimate uses TLC aggregates (already downloaded 2026-10-02):
  FHV Base Aggregate Report 2v9c-2k7f (company-level unique vehicles) and TLC Industry
  Indicators v6kb-cqej (HV industry unique vehicles and drivers).
- Inclusion–exclusion: O(Uber∩Lyft) lies in [E − V − J, min(E, U, L)] with E = U + L + V + J − T. The estimate is exact once Via exits (2021-11+).
- Unit is vehicles, not drivers.

## Changes Made
- Committed the pending pay-floor work on driver-pay-floor-test (6101e8c); branched tlc-multiapp-overlap.
- code/build/build_multiapp_overlap.py → clean_data/tlc_multiapp_overlap_monthly.parquet (89 rows, 2019-01..2026-05)
- code/analysis/multiapp_overlap.r → output/fig/uber_lyft_vehicle_overlap_2019_2026.png,
  output/sum/uber_lyft_vehicle_overlap_2019_2026.tex

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Vehicle units | The company rows report only unique_dispatched_vehicles |
| Bounds before 2021-11 | Via/Juno overlap is not separately identified |
| Upper bound min(E, U, L), not E (plan error, corrected) | Vehicles on 3–4 apps add 2–3 to E. In 2019, E exceeded Lyft's fleet because Juno's fleet rode almost entirely on Uber/Lyft |
| Exclude 2019-01 and 2026-05 from the table and figure | Company-summed trips differ from industry trips by +9.5% and +7.2% (2019-01 is before HV licensing began in Feb 2019; 2026-05 is the latest, likely incomplete). All other months agree within 0.6% |

## Verification Results
- [x] Both scripts exit 0; parquet, png and tex exist; the tex compiles cleanly (pdflatex test)
- [x] 2021-09 reproduces the hand check: E = 36,637; bounds 34,972–36,637
- [x] Post-2021-11 bounds coincide; shares lie in [0,1]; no NaN in key columns
- Results (annual mean, exact 2022+): about 41–50k vehicles on both apps; 55–61% of the
  Uber∪Lyft fleet; ~63–68% of Uber's fleet; ~85–86% of Lyft's fleet. 2019 bounds: 49–65% of the union.

## Open Questions / Blockers
- The estimate counts vehicles, not drivers (industry drivers/vehicle ≈ 1.02). Driver-level overlap would need TLC hack-license data.
- "Ever on both, 2019–2026" is not identified from monthly aggregates.

## Next Steps
- Commit on tlc-multiapp-overlap if the user approves; optionally cite in the proposal.
