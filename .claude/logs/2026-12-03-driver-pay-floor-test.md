# Session: 2026-12-03 — driver pay floor and additive surge test

## Objective
Implement `.claude/plans/driver-pay-floor-and-additive-surge-test.md`: test whether the post-6h-heavy-rain
driver-share drop reflects (A) the TLC pay floor binding or (B) additive driver surge vs multiplicative rider surge.
Neither is presumed; (C) pricing choice is the residual.

## Changes Made
- Committed pre-existing uncommitted work on `disaster-catalog` (user chose "commit first"), then branched to `driver-pay-floor-test`.
- code/build/build_pay_floor_cells.py: new (imports PLATFORM_MAP, FILTER_RULES_SQL, build_weather_lookup from build_od_weather_cells.py).

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Import from build_od_weather_cells.py | module has a `__main__` guard |
| Ratio hist tails: ratio_bin_lo 0.49 = underflow, 3.00 = overflow | real bins span 0.50..2.99 so labels are unambiguous |
| Empty hour-of-week dummy bins (thin platforms) filled with mean fitted gamma | avoids min-norm lstsq zeros |
| User approved cost: Jul-Sep scan, 5-15 min, <300 MB outputs | pre-flight |

## Verification Results
- [ ] Python build runs end-to-end
- [ ] R script runs end-to-end

- .claude/settings.json: hook commands now use absolute project paths (user approved; tested by cd into code/build + Read). Backup in scratchpad.
- code/analysis/driver_pay_floor_surge.r: written, untested (needs cells parquet).

## Step 1 result: gap diagnostic (code/build/diagnose_weather_gaps.py; CSV in scratchpad weather_gaps.csv)
- 45 gap hours Jul-Sep (precip 20, rain6h 33), all whole-city (263/263 zones); August none.
- Trip loss from OD cells: Jul 503,887/14,882,780 (3.386%, matches failed build exactly), Aug 0, Sep 326,411/14,747,839 (2.213%).
- Protected sets: **no gap hour in the Ida window (precip [start-6h,end), r6 [start,end+6h)), Elsa (7/8-7/9) or Henri.** Gaps are 7/2 03:00, 7/7 16:00, 7/15 13-19, 7/19 00-17, 9/16 15-22, 9/28 22 - 9/29 07.
- Classification (plan thresholds): 31 dry, 6 wet, 8 unknown -> plan says Branch B (stop and ask).
  - wet/unknown hours: 7/2 03:00 (ASOS 0.01 in, next MRMS hour max 13.5 mm, precip missing at storm onset),
    7/19 10:00-17:00 (rain6h-only gaps, scattered showers, MRMS neighbours <=1.03 mm), 9/16 18:00-22:00 (rain6h-only, neighbours <=1.05 mm).
  - None has MRMS neighbour near the 25 mm / 50 mm heavy cutoffs; closest is 13.5 mm (7/2 03:00).

## Open Questions / Blockers
- **Decision point 6.3: weather match 96.6% < 98% gate.** Build stopped at July, no outputs written:
  503,887 of 14,882,780 kept trips (3.386%) lack precip_mm or rain6h_mm. Cause: whole-city missing MRMS hours
  upstream (precip: 12 hrs Jul, 8 hrs Sep; rain6h inherits and widens to 19 Jul, 14 Sep). Not a join bug.
  Following `.claude/plans/weather-gap-gate-pay-floor-build.md` (diagnose where gaps fall, then Branch A/B).

## Resolution and results (end of session)
- User chose "Drop + gates": build_pay_floor_cells.py warns at 2-5% loss/month, asserts >5%, hard-asserts no gaps in Ida windows (build_lookup(during)); gap hours documented in header and R table notes.
- Bug fixed: Via had all 168 hour-of-week bins <30 trips -> NaN gammas -> NaN hat_bin; empty bins now filled with mean of observed bins.
- Build ran (384 s, --force overwrote only the partial CSVs of the failed run). cells: 1,419,928 rows, 106 MB, 261 zones, 2021-07-01..09-30, 43.16M trips. Key unique, no NaN keys.
- Dry floor mass point at ratio 1.00 for Uber and Lyft. Heavy-state dates: cur_heavy 10, r6_heavy 10, both_heavy 3 (Uber, Lyft).
- R script ran first time (exit 0). rds shrunk 374 MB -> 11 KB with lean = TRUE. tex files: no \undefined or ??.
- Test A (share of eligible trips at floor): Lyft dry 62.0%, r6_heavy 30.9%, Ida 26.8%; Uber dry 16.4%, r6_heavy 2.9%, Ida 5.2%. Coef vs dry on share_at_floor, r6_heavy: Uber -0.117, Lyft -0.271. Floor binds LESS in heavy rain, pay/floor rises.
- Test B r6_heavy (gamma $, delta; Wald p for delta=0 / gamma=0): Uber pay 4.80, 0.191 (1e-5 / 0.015); Uber fare 1.72, 0.569 (7e-5 / 0.003); Lyft pay 1.89, 0.081 (0.006 / 3e-9); Lyft fare -0.57, 0.504 (3e-5 / 0.65).
- Fare premium rises ~proportionally with normal fare; pay premium is much flatter (Lyft nearly additive, Uber mixed). Magnitudes plausible (gamma < $10, delta < 1).
- Self-score ~85/100 both scripts (runs, headers, checks, tz handled; not scored 90: no independent reviewer run, Via fit thin).

## Next Steps
- Run full year (needs user approval); repeat Test B within OD pair; sensitivity excluding dates of the 14 wet/unknown gap hours.
- Commit new scripts/outputs on driver-pay-floor-test (not done; awaiting user).
