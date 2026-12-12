# CLAUDE.md — Ride-share adaptation to extreme weather (NYC, Hurricane Ida)

<!-- Kept short on purpose: this file loads into every session. Detail lives in
     .claude/rules/ (some files path-scoped, auto-loading when matching code is read)
     and in docs/data_sources.md (read on demand). -->

## Project Overview

This project measures how much ride-share firms (Uber, Lyft, Via, Juno) and their
consumers can adapt to extreme weather events. The climate-adaptation literature asks
how much firms and consumers can mitigate the welfare cost of climate change and extreme
weather; this project answers that question in the market for high-volume for-hire
vehicle (HVFHV) trips in New York City, starting with **Hurricane Ida (landfall remnants
over NYC, 1 September 2021)**.

**Core question:** During an extreme weather event, does the ride-share platform preserve
or increase revenue through price adjustment, and what happens to consumer surplus?

**Theoretical priors (to be tested, not assumed):**
- **Pre-event:** demand to leave affected areas rises shortly before landfall → prices rise
  → driver supply follows demand.
- **During event:** demand falls; prices must rise sharply to compensate drivers for risk
  and for degraded road conditions. Whether revenue rises or falls depends on whether the
  price increase offsets the volume decline (i.e., on the elasticity of the realized
  demand curve conditional on the supply shift).
- **Post-event:** recovery path in volume and price; possible persistent displacement in
  flooded areas.

Both signs on revenue are live hypotheses. Do not write code, tables, or prose that
presumes a positive revenue effect.

---

## Empirical Strategy

### Design 1 — Within-city, spatial DiD (primary)
Compare NYC taxi zones **inside** the Ida-affected footprint (heavy rainfall / flash
flooding / basement-flooding reports) to zones **outside** the footprint but still within
NYC, before vs. after landfall.

```
Y_zt = β (Affected_z × Post_t) + η_z + τ_t + ε_zt
```

- Unit: **taxi zone × hour** (aggregate up to zone × day for slower-moving outcomes)
- Treatment intensity: continuous (mm of rain, peak wind, flood-report density) preferred
  over a binary affected/not indicator — the storm footprint is not sharp.
- FE: zone + time (date × hour), or zone + date and hour-of-week.
- SEs: clustered at the **taxi zone** level; consider two-way zone × date clustering.

### Design 2 — Simple before/after in affected zones
Earnings and volume in affected zones, one week before vs. one week after landfall.
Weakest design (no control for citywide time shocks) — report as a descriptive
benchmark, never as the headline causal estimate.

### Design 3 — Cross-city DiD (Chicago control) — deprioritized
Spec and Chicago TNP comparability caveats are in `docs/data_sources.md`. Don't propose
out-of-city designs unprompted.

### Event-study form (required for all DiD designs)
Report the dynamic version with leads and lags in event time (hours or days relative to
landfall) before any single-coefficient DiD. Pre-event leads are the parallel-trends test
**and** are economically interesting here — the pre-landfall demand spike is a prediction
of the theory, not a violation of the design. Interpret pre-trends carefully: an
anticipatory price/volume spike is anticipation, not a failed design, but it must be
modeled explicitly rather than absorbed into "Post".

---

## Directory Structure

```
fhv_extreme_weather/
├── raw_data/                    # Source data, READ-ONLY
│   ├── hvfhv/                   # NYC TLC High Volume FHV trip records (parquet, monthly)
│   ├── taxi_zones/              # TLC taxi zone shapefile + zone lookup CSV
│   ├── weather/                 # mrms/, stage_iv/, asos/, nysm/, hrrr/
│   ├── flooding/                # nyc311/, fema_nfhl/, usgs_gauges/
│   ├── chicago_tnp/             # Chicago TNP trip records (Design 3)
│   └── subway/                  # MTA ridership; mta_alerts/ (date is UTC!)
├── clean_data/                  # Intermediate pipeline outputs
│   ├── hvfhv_trips_2021.parquet         # cleaned trip-level records, 2021
│   ├── zone_hour_panel.parquet          # MAIN ANALYSIS DATASET: zone × hour
│   ├── zone_day_panel.parquet           # zone × day aggregate
│   ├── weather_zone_hour.parquet        # zone × hour rainfall/wind/flood exposure
│   └── chicago_tract_hour_panel.parquet # Chicago control panel (Design 3)
├── code/
│   ├── build/                   # Data construction (Python)
│   └── analysis/                # Estimation (R); shared utilities in fhv_reg.r
├── docs/                        # data_sources.md, data_introduction.md, proposal/
└── output/                      # fig/ (.png), reg/ (regression .tex), sum/ (summary .tex)
```

Pipeline step → script → output table: `.claude/rules/data-safeguards.md`.

---

## Data — essentials

Source URLs and weather/flood products: `docs/data_sources.md`. HVFHV field definitions,
the full variable glossary, and cleaning filters: `.claude/rules/data-and-variables.md`
(auto-loads when code in `code/` is read — read it directly if writing prose that needs it).

- **HVFHV trips:** ~20M trips/month, ~1 GB per monthly parquet.
  `raw_data/HVFHV_Trip_Data_Data_Dictionary.xlsx` is the authority on field meanings.
- **Price is directly observed** (`base_passenger_fare`). The only caveat is trip
  composition: use `fare_per_mile` / `fare_per_minute` (headline), then OD-pair fixed
  effects, then `price_resid` (robustness only).
- `driver_pay` is net of commission → `base_passenger_fare − driver_pay` is the platform's
  take. No driver ID exists: never add `n_drivers`.
- **Ida timing:** NYC record at Central Park, 3.15 in in one hour (~20:51–21:51 EDT,
  1 Sep 2021). Flooding was extremely localized — use gridded rainfall (MRMS/Stage IV) and
  311 reports, not station data alone. **Do not hardcode Ida's timeline from memory;**
  verify against the downloaded weather data and cite the source in the build script.
- **Timezone:** TLC timestamps are local America/New_York; weather grids are UTC. Convert
  weather once, in `build_weather_panel.py`; store only local time downstream; state the
  timezone in a comment wherever a timestamp is touched. 1 Sep 2021 is EDT (UTC−4).

### Key concepts
- **Unit:** `pu_zone_id × datetime_hour`, 2021. Secondary: zone × date; OD pair × hour.
- **Exposure:** prefer continuous (`precip_max_mm`, `n_flood_311_cum`) over binary
  `affected` (top-tercile `precip_max_mm`; robustness only, cut stated in table notes).
- **Welfare:** consumer loss is not observed. Approximate with (a) change in consumer
  surplus under an estimated demand curve, (b) foregone trips × pre-storm surplus per trip,
  (c) the fare increase paid by trips that still happened. Keep **transfer**, **deadweight
  loss**, and **driver risk compensation** separate in every table and figure.
- **Sample cuts:** analysis window 2021-08-15 to 2021-09-15; placebos = same calendar weeks
  without severe weather and Tropical Storm Henri (2021-08-21/22); report with and without
  airport zones (JFK 132, LGA 138, EWR 1); Manhattan core vs. outer boroughs (Ida's flash
  flooding hit Queens and Brooklyn basement apartments hardest).

---

## Core Principles

- **Plan first** — enter plan mode before non-trivial tasks; plans saved to `~/.claude/plans/`
- **Verify after** — run the script and confirm output exists at the end of every task
  (gates and checks: `.claude/rules/verification-and-quality.md`)
- **Quality gates** — 80 = commit, 90 = peer-review ready, 95 = aspirational
- **[LEARN] tags** — when corrected, save `[LEARN:category] wrong → right` to memory;
  session logs in `.claude/logs/YYYY-MM-DD-<topic>.md`
- **Both signs are live** — never assume the revenue effect's direction in code or prose

## Naming Plans
Always name plans with a name that describes the plan, such as `mrms-rainfall-zone-hour-merge.md`,
never a whimsical name such as `playful-puzzling-sparkle.md`.

---

## Data Safeguards (full rules: `.claude/rules/data-safeguards.md`)

- `raw_data/` is strictly read-only (hook-enforced). New downloads only into the folders
  registered in `.claude/hooks/protect-raw-data.py`. All outputs go to `clean_data/`.
- Check whether an intermediate file exists before creating it. Never overwrite a file in
  `clean_data/` without confirming with the user and stating what will change.
- **Git:** before any multi-file editing session, check `git status`; if there are
  uncommitted changes, flag them and ask whether to commit first. Suggest a branch before
  major transformations; merge to main after the user confirms.
- **Cost:** before any expensive operation, estimate and report cost/time, then wait for
  approval. Never load a monthly HVFHV parquet unfiltered — push column and row filters into
  the scan and collapse to zone × hour in Python. Pull the analysis window first; expand to
  the full year only when a specific question needs it. Subset gridded weather to the NYC
  bounding box during download. Install needed R/Python packages without asking.

---

## Coding Conventions

- **Python** — data acquisition, cleaning, geospatial work, panel construction.
  **R** — estimation, tables, figures (`fixest`, `ggplot2`). R sees only collapsed panels.
- Python: `"Z:/ek559/nys_algal_bloom/NYS algal bloom/code2/Scripts/python.exe"` — never
  `python`, `python3`, or `py`.
- R: `C:\Program Files\R\R-4.6.1\bin\Rscript.exe`.
- Snake_case; header block on every script; `.parquet` for datasets, `.rds` only for small
  R-only objects.
- Language-specific rules (incl. the beamer `wrap_for_beamer()` table rules) are in
  `.claude/rules/python-code-conventions.md` and `.claude/rules/r-code-conventions.md`,
  which auto-load when matching code files are read.

---

## What to Ask Before Acting

If any of the following apply, **stop and ask** rather than proceeding:

1. The task requires writing to `raw_data/` outside a registered download folder
2. The operation will take > 10 minutes or produce > 500 MB of output
3. A file already exists at the output path
4. A download would exceed a few GB (full-year HVFHV, full-day MRMS at native resolution)
5. The Chicago control design would require assuming fare comparability that has not
   been verified against the actual Chicago schema
