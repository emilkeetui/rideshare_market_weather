# Data Sources (reference)

Moved out of CLAUDE.md on 2026-12-03 so it is not loaded into every Claude session.
Field definitions, the variable glossary, and cleaning filters are in
`.claude/rules/data-and-variables.md`.

## Primary: NYC TLC High Volume FHV Trip Records

- Landing page: https://data.cityofnewyork.us/Transportation/2021-High-Volume-FHV-Trip-Records/5ufr-wvc5/about_data
- Canonical bulk parquet: https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page
  (`fhvhv_tripdata_2021-MM.parquet`, one file per month, ~1 GB each)
- Downloader repo (2021 subset): https://github.com/toddwschneider/nyc-taxi-data
- **~20M trips/month.** Never load a full month unfiltered into memory in R.
- Local data dictionary: `raw_data/HVFHV_Trip_Data_Data_Dictionary.xlsx`.

## Weather — temporally and spatially precise

Recommended sources, best first:

| Source | Variable | Resolution | Access |
|---|---|---|---|
| **NOAA MRMS QPE** | radar quantitative precip estimate | **1 km, 2-min / hourly** | NCEI archive, GRIB2 |
| **NCEP Stage IV** | gauge-adjusted precip | 4 km, hourly | NCAR RDA ds507.5 |
| **ASOS / METAR** | wind speed/gust, precip, visibility | point, 1–5 min | Iowa State IEM ASOS archive |
| **NY State Mesonet** | precip, wind | point, 5-min | nysmesonet.org (registration) |
| **HRRR analysis** | 10 m wind | 3 km, hourly | NOAA AWS open-data bucket |
| **NYC 311** | flooding/sewer/catch-basin complaints | address-level, timestamped | NYC Open Data |
| **FEMA NFHL** | floodplain zones | polygon | FEMA Map Service Center |
| **USGS gauges** | stream/tide stage | point, 15-min | USGS NWIS |

**Ida-specific note:** the NYC record was set at Central Park on the evening of
1 September 2021 — 3.15 in of rain in one hour (roughly 20:51–21:51 EDT). Flash flooding
was extremely localized, so **station data alone is not sufficient**: MRMS/Stage IV
gridded rainfall is what gives spatial precision, and 311 flooding reports give the
best available proxy for realized street-level flooding.

## Control city (Design 3 — deprioritized)

The user has said not to pursue out-of-city designs (2026-10-09). Spec kept for reference.

```
Y_ct = β (NYC_c × Post_t) + η_c + τ_t + ε_ct
```

- Chicago TNP trip records: https://data.cityofchicago.org (Transportation Network Providers — Trips)
- **Known constraint:** NYC HVFHV records report `base_passenger_fare` and driver pay for
  every trip; Chicago TNP reports fare **rounded/binned** and at coarser geography (census
  tract, and pickup times rounded to 15 minutes). Chicago is a plausible control only for
  *volume* and *rough* fare levels, not for precise price series. Confirm comparability
  against the actual schema before promising this design.
