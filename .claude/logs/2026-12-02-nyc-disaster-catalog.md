# Session: 2026-12-02 — NYC disaster event catalog

## Objective
Build a catalog of NYC weather disasters (2019–2026) with one row per event, plus an hourly
lookup table keyed on `datetime_hour` so storm periods can be found in the HVFHV zone-hour
panel. Plan: `.claude/plans/nyc-disaster-event-catalog.md`.

## Status
- Plan written 2026-12-02 14:53 and still untracked in git.
- The previous session was cut off while verifying source endpoints with web searches
  (NCEI Storm Events, OpenFEMA, IEM VTEC, HURDAT2, NFIP).
- **Nothing has been built or downloaded yet.** Checked 2026-12-02:
  - no `clean_data/disaster/` folder
  - no `raw_data/disasters/` folder
  - none of the three disaster scripts exist in `code/build/`
  - no `disaster-catalog` branch
- The user asked whether the disaster dataset had been saved. Answer given: no, only the plan
  exists.

## Progress (implementation started after user said "implement the plan")
- Step 0 done: branch `disaster-catalog`; `raw_data/disasters` added to `EXEMPT_DIRS` in
  `.claude/hooks/protect-raw-data.py` and to `.claude/rules/data-safeguards.md`.
  `pre-compact.py` had unrelated uncommitted edits; left alone, carried onto the branch.
- Endpoint probes (2026-12-02) changed three plan details:
  - NFIP dataset is `NfipClaims` **v3** (no `FimaNfipClaims`). Payment fields are
    `netBuildingPaymentAmount`, `netContentsPaymentAmount`, `netIccPaymentAmount`;
    claims also carry a `floodEvent` label (e.g. "Hurricane Ida").
  - Storm Events dir has several `c` dates per year; latest is `c20261119`, so coverage is
    newer than the "April 2026" in the plan. Re-check the last month in the data.
  - HURDAT2 latest is `hurdat2-1851-2025-092326.txt`. IBTrACS last3years reachable.
  - 311: keep only sewer-backup / catch-basin / street+highway flooding descriptors;
    "Flood Light Lamp ..." and "Public Toilet: Flooded" are not flooding.
- Wrote `code/build/download_disaster_sources.py`; extended `download_asos.py`
  (`--start --end --out`, default behavior unchanged). Downloads launched in background.

- Downloads done (~180 MB, `raw_data/disasters`, `weather/{ghcnd,coops}`, `flooding/nyc311`,
  `weather/asos/asos_nyc_2019_2026.csv`). Fixes en route: IEM ASOS 429 -> UA + backoff + 5s pacing;
  PA projects have no `id` field (orderby `gmProjectId`); PA `countyCode` is not zero-padded.
- Step 2 built: `code/build/build_disaster_catalog.py` -> `clean_data/disaster/` (149 events,
  745 event x borough rows, 540 NCEI staging rows, review CSV, codebook). Exit 0.
- **STOP point reached** (plan): tropical rows shown to user; Step 3 (`build_disaster_event_hours.py`) not started.

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Storm Events times parsed literally from `CZ_TIMEZONE` (EST-5 = UTC-5 all year) | Bronx Ida FF record raw 17:51 EST-5 -> 18:51 EDT = 22:51Z = exact NWS FFW issue time (VTEC). Confirms LST, not EDT. |
| MRMS `datetime_hour` is hour-BEGINNING (build_weather_panel.py) | Ida MRMS peak 21:00 label (21-22h EDT) vs ASOS 20:00 bin (obs at :51 covers previous hour): the 1h gap is a labelling convention, not an error. Central Park record hour 20:51-21:51 agrees. |
| NCEI clusters inside the +-500 km track window of a storm that came <=300 km are merged | Henri produced FF clusters on 8/21 and 8/22; closest approach (8/23, as a low) matched the wrong one and both got identical MRMS totals. |
| TC match = event window overlaps closest approach +-24h (or whole track window if <=300 km) | Same reason; plan said closest approach +-24h only. |
| Tropical observed window = hull(MRMS rain run, ASOS wind run within 12h of it); search region = NCEI window U track window | Isaias rain (morning) and wind (afternoon) peaked ~8h apart; Henri's rain preceded its NCEI records. |
| Non-tropical search pad 12h (rain) / 3h (other); run wholly outside NCEI window is dropped | ASOS wind runs +-12h picked unrelated windy hours (30 events did not overlap NCEI). |
| NFIP dataset is `NfipClaims` v3; payments = net building + contents + ICC | `FimaNfipClaims` not served; amountPaid* fields are null. |
| FEMA PA dollars = `federalShareObligated`, NYC counties; NY County total includes MTA/agency projects | Ida NY County PA ~ $521M. Document in codebook. |
| `flash_flood_emergency` NA unless manual | VTEC feed has no emergency flag. |
| Zero-duration events kept (18); Step 3 must emit >= 1 `during` hour | NCEI begin == end for point events. |

## Verification Results
- [x] Build script runs end-to-end (exit 0), selftest passes (parse_damage, saffir_simpson)
- [x] Outputs exist: events 149 x 96, borough 745 x 14, ncei 540 x 25
- [x] Keys: event_id unique; start/end non-null; tz America/New_York survives parquet round trip
- [x] Ida gold check: atcf AL092021, is_tropical, fema 3572;4615, window 17:00-02:00 == ida_event_windows.json `during`, peak 21:00 (MRMS) vs 20:00 (ASOS json) explained above
- [x] Deaths/injuries non-negative ints; no NaN in event_id/start_datetime
- [ ] R `str()` check of datetime_hour (hours table not built yet)
- Tropical (8): Fay, Isaias, Elsa, Henri, Ida, Debby matched to NCEI events; Zeta, Fred TC-only.
  **Ophelia (2023-09-23, 326 km) absent**: beyond TC_ONLY 300 km and no NYC NCEI record within +-24h.
  Beryl (462 km), Chantal (361 km), 2023-01 unnamed (530 km) also not events.

## Open Questions / Blockers
- Does the user want Ophelia (and other 300-500 km storms) as TC rows? Needs `TC_ONLY_RADIUS_KM` ~ 330 (Ophelia only) or higher.
- Storm Events coverage runs to 2026-08 (not April as in the plan); `ncei_coverage` is False for no event.
- Debby (302 km) is attached to a one-record NCEI wind-advisory event: keep as tropical?
- `.claude/hooks/pre-compact.py` has unrelated uncommitted edits (carried on the branch, not committed by this work).

## Next Steps
- On user OK: Step 3 `build_disaster_event_hours.py` (import `phase_bounds` from the catalog script;
  `during` >= 1 hour for zero-duration events), verification 4-7, quality score, commit on `disaster-catalog`.

---
**[COMPACTION NOTE � 2026-12-02T23:27:43Z]**  
Auto-compact triggered. Active plan: `verify-claude-config-dir-move.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---

## 2026-12-03 — User correction: event timing accuracy
- User: current event times are not accurate or robust enough. Step 3 is on hold.
- Diagnosis: start/end come from NCEI report times (point wind reports are reported/estimated times, off by 1–3 h from ASOS peaks in 5/18 cases); one citywide window per event; physical data in hand is hourly only (ASOS routine :51 METARs, MRMS QPE_01H); obs_method falls back to the NCEI window without saying so.
- Proposed: keep the catalog for event *identification*; measure *timing* per zone from sub-hourly physical data (MRMS 15-min/2-min, NYSM 5-min, ASOS 1-min, CO-OPS 6-min, FloodNet), using threshold-exceedance rules; NCEI/VTEC times only as cross-checks. Awaiting user decision → plan mode.
- User: use existing zone-level weather data, no downloads. Plan revised (Step 3 -> `build_disaster_zone_timing.py`): MRMS/URMA zone timing from `weather_zone_hour.parquet` for tropical, flash_flood, severe_thunderstorm (52), winter; ASOS/CO-OPS citywide for wind/coastal; `reported_only` flag instead of NCEI fallback; outputs `nyc_disaster_zone_hours.parquet` + `nyc_disaster_event_timing.parquet`. Awaiting approval.
- 2026-12-03: User approved revised Step 3 plan, HEAT_C=32 / COLD_C=-12, and implementer-assigned hazards for the 8 `other` events. User asked for Sonnet to implement -> delegated to a Sonnet subagent (no commit, no catalog overwrite until STOP point is reviewed).

## 2026-12-03 -- Step 3 implemented (Sonnet subagent): code/build/build_disaster_zone_timing.py
- Ran first time, exit 0, ~150 s compute (4 min wall incl. imports on Z:). Outputs: nyc_disaster_event_timing.parquet (149 rows), nyc_disaster_zone_hours.parquet (4,381,843 rows, 30 MB). Imports helpers from build_disaster_catalog.py (existing __main__ guard; no refactor needed).
- The 8 `other` events are ALL NCEI "Rip Current" (surf/drowning; episode narratives checked: nyc_2019_0730_01, 2019_1001_01, 2020_0522_01, 2021_0522_01, 2022_0617_01, 2023_0727_01, 2024_0621_01, 2024_0705_01). All assigned `reported_only`: no wave/swell/rip product on disk, and MRMS/URMA/ASOS/CO-OPS thresholds do not define the hazard.
- Decisions the plan did not cover: SURGE_THRESHOLD_M = 0.5 m (a-priori, not tuned); TEMP_GAP_HOURS = 12 (heat/cold runs bridge the diurnal cycle; rain gap stays 1 h); CITYWIDE_PAD_HOURS = 3 for ASOS/CO-OPS search; tropical search region = NCEI window U catalog start/end (track-window hull) +-12 h (track window itself is not stored in the events table); added `ncei_overlap`, `asos_peak_wind_*`, `threshold_value/unit`, `winter_qpe`, `reported_only_reason` to the timing table; `weather_missing` in zone-hours = NaN or cover share < 0.5; exposed_hour for citywide sources = hour inside the measured run; warning_active = any sig-W VTEC product of the event's hazard phenomena active for the borough, county UGC plus forecast-zone UGC (zone->borough from Storm Events staging).
- Results: 97 mrms_zone, 31 asos_station, 6 coops_station, 1 urma_zone, 14 reported_only (8 rip current, 5 winter_storm with no zone >= 2.5 mm/h liquid-equivalent, 1 wind with no ASOS hour >= 12 m/s). Ida: citywide peak 2021-09-01 21:00 label, onset 17:00 label (263 zones). STOP point: catalog overwrite NOT done; awaiting user.
- 2026-12-03 review of Sonnet Step 3 (Opus): runs and matches plan. 311 complaints by hours_from_zone_onset jump at h=0 and peak at h=1-3 (pooled rain events) -> onset timing validated; the agent's "33% negative lags" is an artifact of taking the first complaint in [onset-12h, end+12h) (baseline complaints). VTEC "warning after onset" expected: 2.5 mm/h onset is light rain, warnings follow heavy rain; onset is the hour-label start. Real issue: one peak per zone picks different rain bands in multi-band tropical events (Elsa 87 zones onset ~13h after median; Henri 24; Debby 16). Hold catalog overwrite until resolved.
- 2026-12-03: User chose option (a) (union run for tropical zones). Implemented in build_disaster_zone_timing.py (union=is_tropical), plus cleanup (dead code, dtypes/tz assert, temp-file write, --overwrite flag, edge-of-window warning, onset-relative 311 check). Re-run exit 0, 145 s, 4,388,681 rows; keys unique, 263 zones/event, 0 exposed zones without `during`. 311 complaints/h: baseline 69 vs 1,831 at h in [1,3] (ratio 26.7). Henri/Elsa/Debby now one window per zone. SIDE EFFECT: Ida citywide start moved 17:00 -> 08:00 on 9/1 (union pulls in morning showers); the Ida gold check (window 17:00-02:00) no longer matches -> flagged to user; catalog overwrite still pending.
- 2026-12-03: User priority = tropical storms and surges that hit the city. Decisions: TC_HIT_KM=150 (Fay, Isaias, Elsa, Henri, Ida timed; Zeta 201, Fred 198, Debby 302 -> reported_only "remote_tc"); surge >= 0.5 m at the Battery; include Isaias early rain. Pad set to 7 h, not the 8 h offered: Ida's last morning exposed hour is 09:00 = 8 h before 17:00, Isaias rain 7 h before 10:00. Added tropical surge timing (surge_*_measured, surge_peak_m, tc_hit_city) and zone-hour `surge_active`. Re-run in progress.
- 2026-12-03 run 4: exit 0, 158 s, 4,377,898 rows; keys/263 zones/during checks pass; 311 ratio 27.2. Ida onsets 17:00 (190) / 18:00 (73). Isaias onsets 03:00-05:00 (106 zones) and 11:00 (157); surge 13:00-17:00, peak 14:00, 1.33 m. Fay surge 15-21h 0.65 m; Ida 21:00-00:00 peak 22:00 0.69 m; Elsa/Henri surge < 0.5 m -> NaT. reported_only now 17 (8 rip current, 5 winter, 1 wind, 3 remote TC). Codebook revision section appended. Catalog overwrite and commit still pending user.
- 2026-12-03 run 5: user approved (1) catalog overwrite, (2) exclude reported_only, (3) commit. Added update_catalog() to build_disaster_zone_timing.py: catalog start/end/peak := measured for 132 main_sample events; Step 2 values kept as *_catalog (and used as inputs, so reruns are idempotent); new cols timing_source, timing_resolution, tc_hit_city, main_sample; duration recomputed. Exit 0, 152 s; all checks pass; R reads start_datetime as POSIXct America/New_York. Window-based catalog attributes (rain totals, impacts, overlaps) still use the Step 2 window (documented in codebook).
- Git: another session committed this work as b81a84f on disaster-catalog and checked out driver-pay-floor-test in the shared tree. Committed Step 3 revisions to disaster-catalog via a separate worktree so the other session's branch is untouched.
