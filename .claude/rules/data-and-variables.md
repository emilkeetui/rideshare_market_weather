---
paths:
  - "code/**/*.py"
  - "code/**/*.r"
  - "code/**/*.R"
---

# Data Fields, Variable Glossary, and Cleaning Filters

Moved out of CLAUDE.md (2026-12-03) so it loads only when code is being read or written.
Source URLs and weather/flood products are in `docs/data_sources.md`.

## HVFHV trip-level fields (2021 schema)

`raw_data/HVFHV_Trip_Data_Data_Dictionary.xlsx` (TLC official, dataset created 2023-12-14)
is the authority on field definitions — consult it rather than inferring a field's meaning,
and quote it in build-script comments where a definition matters.

| Field | Meaning |
|---|---|
| `hvfhs_license_num` | **HV0002** = Juno, **HV0003** = Uber, **HV0004** = Via, **HV0005** = Lyft (four digits, not two) |
| `dispatching_base_num`, `originating_base_num` | TLC base that dispatched / received the request |
| `request_datetime` | when the passenger requested to be picked up |
| `on_scene_datetime` | driver arrived at pickup — **Accessible Vehicles only**, so mostly null |
| `pickup_datetime`, `dropoff_datetime` | trip start / end |
| `PULocationID`, `DOLocationID` | TLC taxi zone in which the trip began / ended |
| `trip_miles`, `trip_time` | total passenger-trip miles; total passenger-trip seconds |
| `base_passenger_fare` | **base passenger fare before tolls, tips, taxes, and fees — the price actually paid. This is the price variable, directly observed.** |
| `tolls`, `bcf`, `sales_tax`, `congestion_surcharge`, `airport_fee`, `tips` | fare components (bcf = Black Car Fund; airport_fee = $2.50 at LGA/EWR/JFK) |
| `driver_pay` | **total driver pay, excl. tolls and tips, and net of commission, surcharges, and taxes** — the supply-side variable |
| `shared_request_flag`, `shared_match_flag` | pooled ride requested (Y/N) / actually shared (Y/N) |
| `access_a_ride_flag` | trip administered on behalf of the MTA (Y/N) |
| `wav_request_flag`, `wav_match_flag` | wheelchair-accessible requested / matched (Y/N) |

**TLC's own stated limitation:** "As this is the raw trip data provided to TLC, there may
be some noise... unexpected categories or numbers out of expected ranges in some columns."
TLC did not create these data and makes no accuracy representations. This is the
justification for the cleaning filters below — cite it there.

## Identifiers and geography

Unit of observation: `zone_id × datetime_hour` (NYC taxi zone × hour), 2021. Secondary
panels: `zone_id × date`, and OD-pair (`PULocationID × DOLocationID`) × hour for the
evacuation-flow analysis.

| Concept | Variable name |
|---|---|
| TLC taxi zone of pickup | `pu_zone_id` (from `PULocationID`) |
| TLC taxi zone of dropoff | `do_zone_id` (from `DOLocationID`) |
| Borough of pickup zone | `pu_borough` |
| Hour timestamp (America/New_York, floor to hour) | `datetime_hour` |
| Date (America/New_York) | `date` |
| Hours since Ida peak-rainfall onset (signed, event time) | `event_hour` |
| Platform (HV0002 Juno, HV0003 Uber, HV0004 Via, HV0005 Lyft) | `platform` |

## Outcome variables (zone × hour)

| Concept | Variable name |
|---|---|
| Number of trips originating in zone | `n_trips` |
| Total passenger fare (sum of `base_passenger_fare`) | `revenue_passenger` |
| Total driver pay (sum of `driver_pay`) | `revenue_driver` |
| Platform take (revenue_passenger − revenue_driver) | `platform_margin` |
| Mean fare per trip (`base_passenger_fare`, directly observed) | `fare_per_trip` |
| **Mean fare per mile** (headline price measure) | `fare_per_mile` |
| Mean fare per minute | `fare_per_minute` |
| Residualized unit price (optional robustness only — see below) | `price_resid` |
| Mean driver pay per mile | `pay_per_mile` |
| Driver share of fare (`driver_pay / base_passenger_fare`) | `driver_share` |
| Mean wait time (`pickup_datetime − request_datetime`, sec — **not** `on_scene_datetime`, which is Accessible-Vehicles-only and mostly null) | `wait_time` |
| Mean trip distance (mi) | `mean_trip_miles` |
| Mean trip duration (s) | `mean_trip_time` |
| Mean speed (mi/h) — road-condition proxy | `mean_speed_mph` |
| Share of requests that are pooled | `share_shared_request` |
| Share of trips shared with a separately-booked passenger | `share_shared_match` |

**No driver identifier exists in this dataset.** The dictionary lists no hack license or
driver ID field, so unique-driver counts are not constructible. Supply must be proxied by
`n_trips`, `wait_time`, and `driver_pay` per trip. Do not add an `n_drivers` column.

## The price measure

`base_passenger_fare` is the observed price. A raw mean confounds the price level with trip
composition (storm trips were plausibly longer, slower, differently routed). Prefer, in order:

1. **`fare_per_mile` / `fare_per_minute`** — headline price measures. Normalizing by
   distance and duration removes most trip-composition drift.
2. **OD-pair fixed effects** — the same origin–destination pair before vs. during the
   storm is the cleanest available price comparison, and it absorbs route composition
   entirely. Use `feols(log(fare) ~ ... | pu_zone_id^do_zone_id + datetime_hour)` on the
   OD-pair panel.
3. **`price_resid`** — optional robustness only, when a single per-zone-hour price index
   is wanted. Residualize log fare on trip characteristics:

```
log(base_passenger_fare) = f(trip_miles, trip_time) + η_{PU zone} + η_{DO zone}
                           + τ_{hour-of-week} + u_trip
```
`price_resid` at zone × hour = mean of `u_trip` over trips originating in that zone-hour.
Estimate `f(·)` on a **pre-period sample that excludes the storm window**, then predict
out of sample onto the storm window — otherwise the storm's own prices are absorbed into
the baseline. State this explicitly wherever `price_resid` is used. This is a convenience
index, not a correction for a missing variable — the price itself is observed.

## Treatment / exposure variables (zone × hour)

| Concept | Variable name |
|---|---|
| Hourly rainfall over the zone (mm, area-weighted) | `precip_mm` |
| Cumulative storm rainfall to date (mm) | `precip_cum_mm` |
| Max hourly rainfall over the event (mm) | `precip_max_mm` |
| Mean 10 m wind speed (m/s) | `wind_ms` |
| Peak wind gust (m/s) | `gust_ms` |
| Count of 311 flooding complaints in zone-hour | `n_flood_311` |
| Cumulative 311 flooding complaints | `n_flood_311_cum` |
| Share of zone area in FEMA 100-yr floodplain | `share_floodplain` |
| Binary treated indicator (top-tercile `precip_max_mm`) | `affected` |
| Post-landfall indicator | `post_ida` |
| Storm window indicator (during heaviest rainfall) | `during_ida` |

**Prefer continuous exposure (`precip_max_mm`, `n_flood_311_cum`) over the binary
`affected`.** The Ida footprint was not sharp; a binary cut throws away the intensity
variation that identifies the dose-response. Report the binary version as a robustness
check with the tercile cut stated in the table notes.

## Filters applied in cleaning (state in the build script)

Justified by TLC's own caveat in the data dictionary: these are raw base submissions, not
TLC-generated, and contain "unexpected categories or numbers out of expected ranges."

- Drop trips with `base_passenger_fare <= 0` or implausibly large (> $1,000)
- Drop `trip_miles <= 0` or `> 100`; `trip_time <= 60s` or `> 6h`
- Drop `PULocationID`/`DOLocationID` of 264/265 (unknown/outside NYC)
- Consider excluding `access_a_ride_flag == "Y"` from the main sample — MTA-administered
  paratransit trips are not market-priced and do not respond to surge
- **Do not filter on `on_scene_datetime`** — the dictionary states it is populated for
  Accessible Vehicles only, so it is null for most trips. Use
  `pickup_datetime − request_datetime` for `wait_time`, not `on_scene_datetime`.
- Keep the drop rules identical across the pre and post window — an asymmetric filter
  is itself a treatment effect. Report how many rows each filter drops, separately for
  the pre and storm windows: a filter that bites much harder during the storm is
  discarding treatment-relevant data.
