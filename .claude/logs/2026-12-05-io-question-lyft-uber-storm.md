# Session: 2026-12-05 — IO short-paper question; Lyft vs Uber storm test

## Objective
Develop an IO research question for a 10-page paper (consulting audience). Ran a quick exploratory
test: do multi-homing drivers shift from Lyft to Uber in heavy rain?

## Changes Made
- No project code or data changed. Exploratory R scripts in the session scratchpad
  (lyft_uber_storm_test.r, lyft_uber_storm_test_2way.r) on clean_data/zone_hour_panel_trips.parquet
  (2021-08-17..09-17) + weather_zone_hour (precip_mm) + rain6h_zone_hour_2021.

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Merger/UPP question dropped | User: already answered in Econometrica ECTA21773 with better data |
| Question framed as two-sided surplus split + competition for multi-homing drivers | Combines rider-multiplicative / driver-additive surge result with Lyft-vs-Uber storm test |
| Driver risk premium: pay premium is an UPPER bound for drivers who drove, not a lower bound | Revealed preference; fare premium does not identify risk |
| Subway OD data exists (data.ny.gov rapa-97zv 2021, jsu2-fbtj 2024; ~100M rows/yr; station OD x month x dow x hour averages) | Usable for demand model, not storm hours |

## Results (zone x hour, both platforms >=3 trips, FE zone x hour-of-week + date, weights trips, 2-way cluster zone + date)
- Current rain 25+ mm: log(Lyft/Uber trips) -0.255 (0.060); log(Lyft/Uber wait) +0.495 (0.132), +4.7 min;
  log(Lyft/Uber pay per trip) -0.154 (0.073). Rain6h 50+ mm: trips -0.350 (0.122), wait +0.344 (0.076), +5.0 min.
- Lyft trip share (dry baseline ~0.30) falls 4.6 pp (cur 25+) and 6.6 pp (r6 50+).
- Ida night 22-02h: Lyft share 0.306 (week before) -> 0.158; waits Uber 5.95 -> 12.8 min, Lyft 6.8 -> 22.1 min.
- Excluding Ida dates: cur 25+ trips -0.221 (0.049), wait +0.669 (0.083) survive; r6 50+ trip effect loses significance (768 obs).

## Open Questions / Next Steps
- Few storm dates in window (Henri, Ida, few others): extend to full 2021 / multi-year rain hours.
- Completed trips only: unmet Lyft requests invisible, so the Lyft shortfall is a lower bound.
- Composition: Lyft trips relatively longer in heavy rain (+15% miles); fare-per-mile comparisons confounded.
