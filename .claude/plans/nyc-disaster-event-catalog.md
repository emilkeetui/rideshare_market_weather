# Plan: NYC weather-disaster event catalog (2019–2026)

> Written to be executed by a Sonnet model: follow steps in order and stop at the marked
> STOP points. On starting, create the session log
> `.claude/logs/YYYY-MM-DD-nyc-disaster-catalog.md`. Planned 2026-12-02.
>
> **Revised 2026-12-03 (Step 3 rescoped).** The user requires accurate event times. NCEI
> begin/end times are report times, not measurements, and one citywide window per event hides
> zone-level timing. Step 3 now measures timing **per taxi zone from data already on disk**.
> It needs **no new downloads**. It replaces `nyc_disaster_event_hours.parquet` with
> `nyc_disaster_zone_hours.parquet` and adds `nyc_disaster_event_timing.parquet`. It also
> drops the "force ≥1 `during` hour" rule: an event's duration now comes from measurement,
> or the event is flagged `reported_only`.

## Context

The project now covers all NYC tropical cyclones and extreme-rainfall events from 2019 to 2026,
not Ida alone. To find storm periods in the HVFHV zone-hour panel we need a catalog of NYC
weather disasters built from federal and city records. The catalog must have one row per event
with a name, type, deaths, injuries, rainfall, wind, temperature, start/end, damage and FEMA
declaration. It also needs an **hourly lookup table** that can be joined onto `datetime_hour`.
The only existing event-window code is `code/build/define_event_windows.py`. It is Ida-only and
finds the storm window from ASOS data rather than from memory. The catalog generalizes that
logic to every event.

Already in hand and reused, not re-downloaded:
- `clean_data/weather_zone_hour.parquet`: MRMS rainfall + URMA temperature,
  `pu_zone_id × datetime_hour` (tz America/New_York), 263 zones, 2019-01-01 → 2026-09-29.
- `raw_data/taxi_zones/taxi_zone_lookup.csv`: zone → borough.
- `raw_data/hvfhv/` coverage 2020-04 → 2026-07 (sets the `in_hvfhv_coverage` flag).
- `code/build/download_asos.py`: IEM ASOS download pattern (currently 2021 only).
- `clean_data/ida_event_windows.json`: Ida peak hour, used as the gold check.

Scope defaults:
- Catalog window: 2019-01-01 → latest available.
- All hazard types are kept as rows. `is_tropical` is the filter for the hurricane/TS use case.
- No rows are dropped for being "minor"; flags handle that, so weak events remain available as
  placebos.

## Sources (endpoints checked 2026-12-02)

| # | Source | What it gives | Access |
|---|---|---|---|
| 1 | NOAA NCEI Storm Events Database | per-zone/county records: event type, begin/end, deaths/injuries (direct & indirect), property/crop damage, episode narrative; fatalities file (age, sex, location e.g. "In Vehicle") | bulk CSV `https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/` files `StormEvents_details-ftp_v1.0_dYYYY_cYYYYMMDD.csv.gz` and `StormEvents_fatalities-…`; field doc `Storm-Data-Export-Format.pdf` in the same dir. **Coverage currently ends April 2026.** |
| 2 | OpenFEMA (no key) | disaster declarations; NFIP claims; IHP and PA dollars | `https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries`; **NFIP claims: use v3** (`FimaNfipClaims` v2 is frozen/deprecated); `HousingAssistanceOwners`, `HousingAssistanceRenters`, `PublicAssistanceFundedProjectsDetails`. Check each dataset's current version and field names first via `https://www.fema.gov/api/open/v1/DataSets` and `…/v1/OpenFemaDataSetFields`. OData paging `$top=10000&$skip=`. |
| 3 | NHC HURDAT2 (Atlantic, 1851–2025) | 6-hourly best tracks: ATCF id, name, status (HU/TS/TD/EX/LO/SD/SS), lat/lon, max wind kt, min pressure, landfall flag `L` | latest `hurdat2-1851-2025-*.txt` in `https://www.nhc.noaa.gov/data/hurdat/` |
| 4 | NCEI IBTrACS v04r01 | **2026 season** (HURDAT2 lacks it; provisional) | `https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.last3years.list.v04r01.csv` |
| 5 | NCEI GHCN-Daily via Access Data Service | official daily PRCP, SNOW, TMAX, TMIN, AWND, WSF2, WSF5 | `https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&stations=USW00094728,USW00014732,USW00094789&dataTypes=PRCP,SNOW,SNWD,TMAX,TMIN,AWND,WSF2,WSF5&startDate=2019-01-01&endDate=<today>&units=metric&format=csv` (Central Park, LGA, JFK) |
| 6 | IEM ASOS (existing script) | hourly precip, sustained wind, gust, temp | extend `code/build/download_asos.py` |
| 7 | NOAA CO-OPS, The Battery 8518750 | max water level, storm surge (observed − predicted) | `https://api.tidesandcurrents.noaa.gov/api/prod/datagetter` products `hourly_height` + `predictions` (interval=h), `datum=MHHW`, `time_zone=gmt`, `units=metric`; ≤1 year per request |
| 8 | NWS watches/warnings (IEM VTEC archive) | issuance times of TS/Hurricane/Flash-Flood/Coastal-Flood/High-Wind/Winter/Heat watches & warnings; Flash Flood Emergency flag | `https://mesonet.agron.iastate.edu/json/vtec_events_byugc.py` (read `?help` first; takes `ugc`, `sts`, `ets`) |
| 9 | NYC 311 (NYC Open Data `erm2-nwe9`) | street-flooding / sewer-backup / catch-basin complaints | Socrata SoQL `https://data.cityofnewyork.us/resource/erm2-nwe9.json` |
| 10 | FRED CPIAUCSL | CPI-U to deflate damages | `https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL` |
| 11 | NHC Tropical Cyclone Reports; nyc.gov Emergency Executive Orders | US-wide TC deaths/damage narrative; NYC state of emergency / travel ban | manual entry with URL citation (tropical events only) |

NOAA's Billion-Dollar Disasters product was retired in May 2025 and is now kept by Climate
Central. Its events are national in scope, so it is **not** used for NYC damage.

## Variables

### `clean_data/disaster/nyc_disaster_events.parquet` (+ `.csv`), one row per event

**Identity / classification**
`event_id` (e.g. `nyc_2021_0901_01`), `event_name` (NHC name for TCs, e.g. "Ida"; else
`"YYYY-MM-DD <primary hazard>"`), `name_source`, `event_type_primary` (tropical_cyclone,
flash_flood, coastal_flood, wind, winter_storm, heat, cold, severe_thunderstorm, tornado),
hazard booleans `hazard_rain`, `hazard_wind`, `hazard_surge`, `hazard_tornado`, `hazard_snow`,
`hazard_heat`, `hazard_cold`, `ncei_event_types` (`;`-joined), `ncei_episode_ids`,
`n_ncei_records`, `is_tropical`, `is_significant` (any death/injury/damage>0/FEMA/warning).

**Tropical cyclone (from HURDAT2/IBTrACS; null if not tropical)**
`atcf_id` (e.g. AL092021), `tc_status_at_closest` (HU/TS/TD/EX/…; distinguishes remnants from a
named storm), `tc_wind_kt_at_closest`, `tc_pressure_mb_at_closest`, `tc_closest_km` (to Central
Park 40.7812, −73.9665, track interpolated to hourly), `tc_closest_time`,
`tc_lifetime_max_wind_kt`, `tc_lifetime_max_category` (Saffir–Simpson),
`tc_landfall_within_200km`, `tc_track_source` (HURDAT2 / IBTrACS-provisional), `nhc_tcr_url`.

**Timing (all America/New_York, tz-aware)**
`start_datetime`, `end_datetime` (= observed-weather window when available, else NCEI),
`start_datetime_ncei`, `end_datetime_ncei`, `start_datetime_obs`, `end_datetime_obs`,
`start_date`, `end_date`, `duration_hours`, `peak_hour` (max citywide MRMS-rain hour, or
max-gust hour for non-rain events), `first_watch_issued`, `first_warning_issued`,
`nws_products` (VTEC phenom.sig list, e.g. `TR.W;FF.W`), `flash_flood_emergency`,
`warning_lead_hours` (start − first watch/warning). Also `day_of_week_start`,
`holiday_overlap` (US federal), `in_hvfhv_coverage`, `overlapping_event_ids`.

**Rainfall**
`rain_total_mm_knyc` (GHCN Central Park, official), `rain_total_mm_max_station`,
`rain_max_1h_mm_asos`, `mrms_rain_city_mean_mm` (area-weighted citywide event total),
`mrms_rain_zone_max_mm`, `mrms_rain_max_1h_zone_mm`, `mrms_share_zones_over_50mm`.

**Wind / temperature / snow / coast**
`wind_max_sustained_ms`, `gust_max_ms`, `gust_station` (ASOS; LGA/JFK preferred, KNYC is
tree-sheltered), `temp_max_c`, `temp_min_c` (GHCN Central Park over event dates),
`snowfall_mm`, `water_level_max_m_mhhw`, `surge_max_m` (Battery).

**Impacts (kept separate, never summed; each is a different concept)**
`deaths_direct`, `deaths_indirect`, `injuries_direct`, `injuries_indirect`,
`deaths_in_vehicle`, `deaths_in_home` (fatality-file location codes; relevant to ride-share and
basement flooding), `damage_property_usd`, `damage_crops_usd` (NWS estimates, nominal),
`damage_property_usd_2024` (CPI-U), `nfip_claims_n`, `nfip_paid_usd` (building + contents +
ICC, NYC counties, dateOfLoss in window), `fema_ihp_usd`, `fema_pa_obligated_usd`,
`n_flood_311`.

**FEMA declaration**
`fema_declared`, `fema_disaster_numbers`, `fema_declaration_types` (DR/EM/FM),
`fema_declaration_date`, `fema_incident_begin`, `fema_incident_end`, `fema_title`,
`fema_ia_declared`, `fema_pa_declared`, `fema_hm_declared`, `fema_nyc_counties` (list).

**Manual (tropical events only, cited)**
`nyc_state_of_emergency`, `nyc_travel_ban`, `manual_source_urls`.

**Provenance**
`sources`, `ncei_coverage` (False if after the last Storm Events month), `review_status`, `notes`.

### `clean_data/disaster/nyc_disaster_event_borough.parquet` (event × borough)
Deaths/injuries/damage by county, NFIP, FEMA designation, MRMS borough mean rain, `n_flood_311`.

### ~~`nyc_disaster_event_hours.parquet`~~ (superseded 2026-12-03 by the two tables below)

### `clean_data/disaster/nyc_disaster_event_timing.parquet` (one row per event)
- `event_id`
- `timing_source` ∈ {`mrms_zone`, `urma_zone`, `asos_station`, `coops_station`,
  `reported_only`}
- `timing_resolution` ∈ {`zone`, `citywide`}
- `start_measured`, `end_measured`: earliest zone onset and latest zone end, or the station
  run for citywide sources
- `peak_measured`
- `n_zones_exposed`
- `start_ncei`, `end_ncei`
- `ncei_gap_hours`: `peak_measured` − NCEI begin
- `first_warning_issued`, `warning_to_onset_hours`
- `flood311_lag_hours_median`: zone onset → first 311 flood complaint in that zone; rain
  events only
- `rain_threshold_mm`: the threshold used, stored for sensitivity runs

### `clean_data/disaster/nyc_disaster_zone_hours.parquet` (**the FHV merge key**)
**Key and coverage.** One row per `event_id × pu_zone_id × datetime_hour` (tz
America/New_York). It covers **all 263 zones**, exposed and unexposed, so DiD controls are
present. Hours run from the event's citywide pre start to its post end
(`phase_bounds()`, 72h/72h).

**Columns**
- From `weather_zone_hour.parquet`, unchanged: `precip_mm`, `precip_cover_share`, `temp_c`.
- `exposed_hour`: this zone-hour is over the hazard threshold.
- `zone_exposed`: the zone has any exposed hour in this event.
- `zone_onset`, `zone_end`, `zone_peak_hour`.
- `phase` ∈ {pre, during, post}:
  - If the zone was exposed: relative to the zone's own onset/end.
  - If not: relative to the citywide measured window.
- `hours_from_zone_onset`.
- `event_hour`: signed hours from the citywide `peak_measured`; glossary name.
- `warning_active`: a VTEC warning is active for the zone's borough (county UGC).
- `n_flood_311`: 311 flood complaints in this zone-hour.
- `timing_source`.

**Rules**
- Unique on `(event_id, pu_zone_id, datetime_hour)`.
- Overlapping events keep both rows, so the join is many-to-many by design. Document this.
- `reported_only` events are kept but excluded by default in analysis. The codebook says so.

### Audit/side outputs
`nyc_disaster_ncei_records.parquet` (record-level staging), `nyc_disaster_review.csv`,
`nyc_disaster_codebook.md` (variable, definition, unit, source URL).

## Implementation steps

### Step 0 Setup
1. `git status` (expect clean `master`). Run `git checkout -b disaster-catalog`.
2. Add `"raw_data/disasters"` to `EXEMPT_DIRS` in `.claude/hooks/protect-raw-data.py` and to
   the list in `.claude/rules/data-safeguards.md`. Tell the user this was done.
3. Shell notes:
   - Prefix Python with `PYTHONIOENCODING=utf-8`, because cp1252 crashes on duckdb progress output.
   - Never put `>` or `2>/dev/null` in a Bash command that mentions `raw_data/`; the hook blocks it.
   - Use the Glob/Read tools to list raw_data.

### Step 1 Downloads: `code/build/download_disaster_sources.py`
- CLI `--source {storm_events,openfema,tc_tracks,nws_vtec,ghcnd,coops,nyc311,cpi,all}`.
- Use one shared `fetch(url, path)` helper. It is resume-safe (skip if the file exists and is
  non-empty), prints URL/target/bytes, and appends to
  `clean_data/disaster_download_manifest.csv`. Follow `download_asos.py` style (urllib, header
  block with URLs + access date).
- Targets:
  - `raw_data/disasters/storm_events/`: details + fatalities, 2019–2026. Parse the directory
    listing and take the latest `c` date per year.
  - `raw_data/disasters/openfema/`:
    - declarations filtered `state eq 'NY'` and incidentType ne 'Biological' (excludes COVID)
    - NFIP v3 for county FIPS 36005/36047/36061/36081/36085 with dateOfLoss ≥ 2019-01-01
    - IHP/PA filtered to the disaster numbers found
  - `raw_data/disasters/tc_tracks/`
  - `raw_data/disasters/nws_vtec/`: one JSON per UGC. UGCs = county UGCs
    `NYC005, NYC047, NYC061, NYC081, NYC085` plus the NYC forecast-zone UGCs. Derive the zone
    UGCs from Storm Events zone records (`CZ_TYPE='Z'`) and print them; don't hardcode.
  - `raw_data/weather/ghcnd/`
  - `raw_data/weather/coops/` (yearly chunks)
  - `raw_data/flooding/nyc311/`: first run a SoQL `group by complaint_type, descriptor` with
    `descriptor like '%Flood%' OR like '%Sewer Backup%'` and print it. Then download the chosen
    descriptors with `created_date` ≥ 2019 (local time per Socrata).
  - `raw_data/disasters/cpi/`
- Extend `code/build/download_asos.py` with `--start --end --out` args. The defaults must leave
  current behavior unchanged, because `define_event_windows.py` depends on `asos_nyc_2021.csv`.
  New output: `raw_data/weather/asos/asos_nyc_2019_2026.csv` (request one station-year at a time).
- **Cost estimate (report before running):** about 200–400 MB total and 15–30 min, dominated by
  ASOS/IEM pacing and 311 paging. Every source except possibly ASOS is under the 500 MB / 10-min
  gates. Report the ASOS estimate and proceed.

### Step 2 Build: `code/build/build_disaster_catalog.py`
Constants at top: `MERGE_GAP_HOURS=12`, `TC_MATCH_RADIUS_KM=500`, `TC_ONLY_RADIUS_KM=300`,
`RAIN_RUN_THRESHOLD_MM=2.5` (citywide zone-max hourly MRMS), `PRE_MAX_HOURS=72`, `POST_HOURS=72`.
1. **NCEI records.**
   - Read details/fatalities and keep `STATE == 'NEW YORK'` rows whose county or zone is in NYC.
     County: `CZ_TYPE='C'`, FIPS 5/47/61/81/85. Zone: `CZ_TYPE='Z'`, `CZ_NAME` matching
     Manhattan/New York, Bronx, Kings/Brooklyn, Queens, or Richmond/Staten Island.
   - Print the distinct `(CZ_TYPE, CZ_FIPS, CZ_NAME)` and assert all 5 boroughs appear.
   - **Timezone:** parse the UTC offset literally from `CZ_TIMEZONE` (e.g. `EST-5` → −5h),
     convert to UTC, then to America/New_York, once and only here. Comment the convention.
   - Parse damage strings (`"10.00K"`, `"1.5M"`, `"2B"`, `""`) with a unit-tested helper.
2. **Cluster into events.** Group by `EPISODE_ID`, then merge episodes whose windows are within
   `MERGE_GAP_HOURS`. Assign `event_id`.
3. **TC matching.**
   - Parse HURDAT2 and IBTrACS (2026), interpolate tracks to hourly, and compute the haversine
     distance to Central Park.
   - Attach a TC to an event if its closest approach is ≤`TC_MATCH_RADIUS_KM` within event
     window ±24h.
   - Add TC-only rows (no NCEI record) for storms ≤`TC_ONLY_RADIUS_KM`, with `n_ncei_records=0`.
     These are useful weak/placebo events.
4. **Observed window.** Generalize `define_event_windows.py`:
   - Rain events: take the contiguous run of citywide zone-max MRMS hours ≥ threshold that
     contains the peak inside the NCEI window ±12h. Read it from `weather_zone_hour.parquet`,
     filtered with duckdb.
   - Non-rain events: use the ASOS gust/temp series instead.
   - Fill the `*_obs` columns.
5. **Attributes.**
   - Weather: GHCN, ASOS, CO-OPS (convert GMT→NY here), MRMS metrics.
   - Impacts: NFIP/IHP/PA, 311 counts.
   - NWS: VTEC first watch/warning.
   - FEMA: declaration matches if the incident period overlaps the event and the county is in NYC.
   - CPI deflation to 2024 $.
   - Borough table via the zone→borough lookup.
6. **Manual entries.** Read optional `raw_data/disasters/manual/nyc_disaster_manual.csv`
   (event_id, state of emergency, travel ban, URLs). Fill only for `is_tropical` events, citing
   each URL.
7. **Write outputs** to `clean_data/disaster/`.
   - Check for existing files first and warn.
   - Enforce dtypes and print `df.dtypes`.
   - Write with `engine="pyarrow"` and `index=False`, then read back and validate.
8. Write the review CSV and the codebook.

**STOP:** show the user the `is_tropical` rows (name, atcf_id, start/end, peak_hour, deaths,
FEMA) and any events the matching left ambiguous before Step 3.

### Step 3 Measured zone timing: `code/build/build_disaster_zone_timing.py` (revised 2026-12-03)

**Inputs (all on disk; no downloads)**

| Input | Gives | Resolution |
|---|---|---|
| `clean_data/disaster/nyc_disaster_events.parquet` | event list, hazard type, NCEI and track search windows, first watch/warning | event |
| `clean_data/weather_zone_hour.parquet` | MRMS `precip_mm` (hour-beginning label), URMA `temp_c`, `precip_cover_share` | 263 zones × hour, 2019-01-01 → 2026-09-29 |
| `raw_data/weather/asos/asos_nyc_2019_2026.csv` | gust, sustained wind, temperature (routine :51 METARs only) | 4 stations (NYC/LGA/JFK/EWR) × hour |
| `raw_data/weather/coops/battery_*.csv` | observed − predicted water level | Battery × hour |
| `raw_data/flooding/nyc311/nyc311_flooding_2019_today.csv` | flood complaints with `created_date` and lat/lon | point × minute |
| `raw_data/disasters/nws_vtec/vtec_NYC0{05,47,61,81,85}_*.json` | warning issue/expire per county (= borough) | borough × minute |
| `raw_data/taxi_zones/taxi_zones_shp`, `taxi_zone_lookup.csv` | zone polygons, zone → borough | zone |

Import `hour_floor`, `hour_ceil`, `phase_bounds`, `contiguous_run`, and the ASOS/CO-OPS
readers from `build_disaster_catalog.py`; don't copy them.

**Timing rule by hazard.** All constants go at the top of the script.

| `event_type_primary` (n) | Source | Resolution | Exposed hour |
|---|---|---|---|
| tropical_cyclone (8), flash_flood (20), **severe_thunderstorm (52)** | MRMS `precip_mm` | zone | `precip_mm ≥ ZONE_RAIN_THRESHOLD_MM` (2.5; sensitivity 7.6) |
| winter_storm (22) | MRMS liquid-equivalent `precip_mm` | zone | same rule; flag `winter_qpe` (radar QPE is weaker in snow) |
| heat (1) / cold | URMA `temp_c` | zone | `temp_c ≥ HEAT_C = 32` (90 °F) / `≤ COLD_C = −12` (user-approved 2026-12-03) |
| wind (32) | ASOS max(gust, sustained), max over LGA/JFK/EWR (KNYC is sheltered) | citywide | `≥ WIND_RUN_THRESHOLD_MS` (catalog constant) |
| coastal_flood (6) | CO-OPS Battery surge | citywide | `≥ SURGE_THRESHOLD_M` |
| other (8) | implementer inspects each (NCEI types + narrative), assigns one of the above or `reported_only`, and lists the choices in the log and codebook (user-approved 2026-12-03) | — | — |

Severe thunderstorms move as cells across the city, and MRMS rain marks the cell's passage
through each zone. So these events are timed per zone from MRMS, with ASOS gusts as a
citywide confirmation column only. Wind-only events (nor'easters, high wind) are large-scale
and smooth, so citywide ASOS timing fits them.

**Zone run (rain hazards)**
1. Search region: the NCEI window ∪ the TC track window, ±`SEARCH_PAD_HOURS`.
2. In each zone, find the zone's max hour inside the region. If it is under the threshold, the
   zone is not exposed.
3. Otherwise the run is the contiguous exposed hours around that peak. A run may bridge a gap
   of up to `RAIN_GAP_HOURS = 1` hour below the threshold.
4. A missing `precip_mm`, or `precip_cover_share < 0.5`, breaks the run and sets a flag.
5. Timestamps are already America/New_York in the parquet. Assert this; don't convert again.

**`reported_only` rule**
- For each citywide-source event, the measured run must overlap the NCEI window
  ±`CONFIRM_PAD_HOURS = 2`.
- For each zone-source event, at least one zone must be exposed inside the search region.
- Otherwise `timing_source = reported_only`. The event keeps its NCEI times, and its rows are
  flagged. **It never falls back silently.**
- This covers most of the 18 zero-duration point wind reports. Each one is either confirmed by
  MRMS/ASOS within ±2h or flagged.

**311 flood complaints to zones.**
- Spatially join lat/lon (EPSG:4326) to the taxi zone polygons (EPSG:2263).
- Log and assert the CRS before the join.
- Report the number of records dropped for missing coordinates.
- `created_date` is local time (Socrata). Floor it to the hour.

**Write**
- Check for existing files first.
- Print `dtypes`.
- Use `engine="pyarrow"` and `index=False`.
- Read the files back and validate them.

**Size and time estimate:** about 149 events × 263 zones × about 150–250 h, roughly 6–10M rows
and roughly 50–150 MB. Runtime is a few minutes; the duckdb filter on the 136 MB weather
parquet on Z: dominates. Both are under the 500 MB / 10-min gates. Report actuals.

**STOP (after verification):** show the user the timing table summary:
- counts by `timing_source`
- the `ncei_gap_hours` distribution by hazard
- the list of `reported_only` events

Then ask whether to overwrite `nyc_disaster_events.parquet` so that its
`start_datetime`/`end_datetime`/`peak_hour` take the measured values. NCEI values stay in
`*_ncei`. Give a diff summary of how many events change and by how much.

## Verification
1. All scripts exit 0 using the venv path, and every output file exists.
2. **Ida gold check:**
   - A row exists with `atcf_id == "AL092021"`, `is_tropical`, and `fema_declared`.
   - Its `peak_hour` is on the evening of 2021-09-01 local time.
   - It matches `peak_hour_local` in `clean_data/ida_event_windows.json`.
3. **Storm Events timezone check:** the converted begin time of Ida's NYC flash-flood records
   falls within ±3h of that peak. Print raw vs converted. If it is off by about 1h, the source
   is in LST; document that and fix it.
4. Print the tropical list. Candidates to *check for, not assert*: Fay (2020-07), Isaias
   (2020-08), Elsa (2021-07), Henri (2021-08), Ida (2021-09), Ophelia (2023-09), plus any
   2024–2026 storms. Report any that are missing to the user.
5. Keys:
   - `event_id` is unique.
   - `(event_id, pu_zone_id, datetime_hour)` is unique in the zone-hours table.
   - Every event has all 263 zones.
   - Every exposed zone has ≥ 1 `during` hour, by construction rather than by forcing.
   - `datetime_hour` is tz America/New_York; in R, `str(arrow::read_parquet(...))` shows
     POSIXct with `tzone="America/New_York"`.
6. Plausibility:
   - Deaths/injuries are non-negative integers.
   - No NaN in `event_id`/`start_datetime`.
   - The damage parser unit cases pass.
   - Events after the NCEI coverage end have `ncei_coverage=False`.
7. **Timing accuracy (Step 3).** Print each of these and report them; don't tune thresholds to
   pass them.
   - **Ida:** citywide `peak_measured` is on the evening of 2021-09-01 local, at the 21:00
     label (hour-beginning, per `build_weather_panel.py`). Show zone onsets across boroughs.
   - **311 lag:** for rain events, the median lag from zone onset to first flood complaint
     should be 0–3h. Many negative lags would mean a timing error.
   - **VTEC:** the distribution of flash-flood/severe-thunderstorm warning issue time minus the
     measured onset of the warned borough.
   - **NCEI:** `ncei_gap_hours` by hazard, and the number of `reported_only` events by hazard.
   - **Sensitivity:** rerun with a 7.6 mm/h threshold. Report the change in
     `n_zones_exposed` and onset times for the tropical events.
8. Score against `.claude/rules/verification-and-quality.md` (≥80 to commit). Update the session
   log and commit on the branch.

## Post-implementation revisions (2026-12-03, user decisions)
- Tropical union rule restricted to the storm window: hull(NCEI, catalog start/end) ± `UNION_PAD_HOURS = 7`.
- `TC_HIT_KM = 150`: Fay, Isaias, Elsa, Henri, Ida timed; Zeta, Fred, Debby → `reported_only` (remote_tc).
- Surge (Battery, ≥ 0.5 m) timed as a second, citywide channel for hit-city tropical storms; zone-hours `surge_active`.
- Catalog `start_datetime`/`end_datetime`/`peak_hour` overwritten with measured values (Step 2 values kept as `*_catalog`).
- `reported_only` events excluded from analysis by default (`main_sample`).
