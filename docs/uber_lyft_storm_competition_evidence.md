# Uber vs Lyft in heavy rain: who gets the surge, prices, waits, and multi-homing drivers

*Written 2026-12-13. Collects numbers already in the project; no new estimation was run.
Sample: NYC HVFHV trips, Jul–Sep 2021 (pay-floor cells) and 2021-08-17..09-17 (zone-hour
comparison), unless stated.*

## Summary: the claims checked one by one

| # | Claim | Verdict | Key number |
|---|---|---|---|
| 1 | Surge pricing does not all go to drivers | **Supported**, with one exception (Uber, first heavy hour) | Fare premium rises ~0.50–0.75 per $1 of normal fare; pay premium ~0.08–0.19 |
| 2 | Uber passes more of the surge to drivers than Lyft | **Supported** | Pay premium / fare premium: Uber 0.64–0.88, Lyft 0.24–0.42 |
| 3a | Lyft has lower prices in normal weather | **Barely**: about 2% lower, not tested | Typical dry trip $17.60 (Lyft) vs $18.01 (Uber) |
| 3b | Lyft has smaller surges | **Supported** (in dollars) | Typical-trip fare premium $3.5–6.6 smaller on Lyft |
| 4 | Uber pays drivers more | **Supported, in dry weather too** | Typical dry trip pay $12.52 (Lyft) vs $14.73 (Uber); dry driver share 0.74 vs 0.88 |
| 5 | Multi-homing drivers are common | **Supported** (vehicles, not drivers) | 2021: 80–85% of Lyft's fleet and 60–64% of Uber's also on the other app |
| 6 | Multi-homers move to Uber in storms | **Consistent, not directly observed** | No driver ID; inferred from trips falling *and* waits rising on Lyft relative to Uber |
| 7 | Waits are longer on Lyft in storms | **Supported** | log(Lyft/Uber wait) +0.495 (0.132) at ≥25 mm/h, about +4.7 min |
| 8 | Lyft "competes for riders" | **Partly**: lower storm prices, but Lyft *loses* rider share | Lyft trip share falls 4.6–6.6 pp in heavy rain |

**Revised story the numbers support.** In normal weather Uber and Lyft charge almost the same
fare per trip, but Uber pays drivers about $2 more per typical trip. In heavy rain both raise
fares roughly in proportion to the normal fare, but Lyft raises them less (by $3.5–6.6 less on a
typical trip). Lyft also passes a much smaller part of its surge to drivers (24–42% of the fare
premium vs 64–88% at Uber). The result is a larger pay gap during storms. Lyft completes fewer
trips relative to Uber, and its relative waits rise. Since Lyft's waits rise while its trips
fall, the shortfall is on the supply side (fewer drivers), not the demand side. A shift of
multi-homing drivers to Uber fits this, but the data cannot show it trip by trip. Lyft's lower
storm prices do not win riders: Lyft rations by queue rather than by price.

---

## 1. Surge does not all go to drivers (Test B, additive vs multiplicative)

Source: `code/build/build_pay_floor_cells.py`, `code/analysis/driver_pay_floor_surge.r`;
outputs `output/sum/pay_floor_wald_2021.csv`, `output/reg/driver_pay_floor_surge_2021.tex`.
Method: `docs/surge_additive_vs_multiplicative_test.md`.

Specification (Uber and Lyft separately, trip-weighted, cells = zone × date × rain state × pay
ventile, Jul–Sep 2021):

    resid = beta * hat + sum_s [gamma_s + delta_s * hat] * 1{state = s} + zone FE + month FE + dow FE

SEs two-way clustered by pickup zone and pickup date. `resid` = actual minus dry-weather prediction
(fare or driver pay); `hat` = dry-weather prediction. Rain states: `cur_heavy` = current hour
≥ 25 mm; `r6_heavy` = previous 6 h ≥ 50 mm; `both_heavy` = both.

| Model | State | gamma ($) (SE) | delta (SE) | p(delta=0) | p(gamma=0) |
|---|---|---|---|---|---|
| Uber fare | cur_heavy | 9.09 (1.02) | 0.090 (0.076) | 0.24 | 5e-14 |
| Uber fare | r6_heavy | 1.72 (0.56) | 0.569 (0.137) | 7e-5 | 0.003 |
| Uber fare | both_heavy | 2.66 (1.31) | 0.658 (0.032) | 1e-35 | 0.045 |
| Uber pay | cur_heavy | 9.97 (1.54) | −0.035 (0.020) | 0.075 | 5e-9 |
| Uber pay | r6_heavy | 4.80 (1.93) | 0.191 (0.041) | 1e-5 | 0.015 |
| Uber pay | both_heavy | 8.74 (2.51) | 0.153 (0.008) | 1e-34 | 0.0008 |
| Lyft fare | cur_heavy | 1.85 (0.69) | 0.129 (0.027) | 6e-6 | 0.009 |
| Lyft fare | r6_heavy | −0.57 (1.24) | 0.504 (0.114) | 3e-5 | 0.65 |
| Lyft fare | both_heavy | −2.45 (0.68) | 0.745 (0.095) | 8e-12 | 0.0005 |
| Lyft pay | cur_heavy | 2.00 (0.45) | −0.019 (0.006) | 0.002 | 3e-5 |
| Lyft pay | r6_heavy | 1.89 (0.29) | 0.081 (0.029) | 0.006 | 3e-9 |
| Lyft pay | both_heavy | 1.15 (0.27) | 0.112 (0.031) | 0.0006 | 5e-5 |

Reading: after 6 h of heavy rain the fare premium rises by about 50–75 cents per $1 of normal
fare (close to multiplicative; Lyft r6_heavy cannot reject gamma = 0). The pay premium rises only
8–19 cents per $1 (close to additive). The rider pays a proportional surge and the driver gets a
smaller, flatter add-on, so the platform keeps a share of the surge, larger on longer trips.

**Exception:** in the first heavy hour (`cur_heavy`) Uber's fare premium is itself flat
(~$9, delta not significant) and its pay premium is about the same size (~$10). At that point
Uber passes almost the whole premium to drivers (driver share 0.986 in that state, table 2).

## 2. Uber passes more of the surge to drivers than Lyft

### 2a. Premium on a typical trip (computed from the table above)

Evaluated at a normal fare of $18 (2021 median base fare, post-filter, $17.90) and at each
platform's median predicted pay (`ventile_cut_10` in `output/sum/pay_floor_dry_model_coefs_2021.csv`:
Uber $14.87, Lyft $13.05).

| State | Uber fare prem. | Uber pay prem. | Uber pay/fare | Lyft fare prem. | Lyft pay prem. | Lyft pay/fare |
|---|---|---|---|---|---|---|
| cur_heavy | $10.72 | $9.45 | 0.88 | $4.16 | $1.75 | 0.42 |
| r6_heavy | $11.96 | $7.64 | 0.64 | $8.50 | $2.95 | 0.35 |
| both_heavy | $14.51 | $11.01 | 0.76 | $10.97 | $2.62 | 0.24 |

### 2b. Descriptive means (`output/sum/pay_floor_descriptives_2021.tex`)

| Platform, state | Trips | Driver share | Pay / TLC floor | Share at floor | Resid. pay | Resid. fare | Pay/fare resid. |
|---|---|---|---|---|---|---|---|
| Uber dry | 24,662,258 | 0.883 | 1.355 | 0.164 | $0.65 | $0.42 | — |
| Uber cur_heavy | 39,355 | 0.986 | 2.445 | 0.035 | $10.33 | $11.67 | 0.89 |
| Uber r6_heavy | 106,500 | 0.822 | 2.128 | 0.029 | $9.62 | $16.94 | 0.57 |
| Uber both_heavy | 23,103 | 0.898 | 2.860 | 0.002 | $13.26 | $19.75 | 0.67 |
| Uber Ida (2 dates) | 165,608 | 0.956 | 2.141 | 0.052 | $9.43 | $11.52 | 0.82 |
| Lyft dry | 9,949,033 | 0.742 | 1.155 | 0.620 | $0.17 | $0.19 | — |
| Lyft cur_heavy | 14,918 | 0.714 | 1.303 | 0.467 | $1.79 | $4.89 | 0.37 |
| Lyft r6_heavy | 39,797 | 0.606 | 1.446 | 0.309 | $3.44 | $12.36 | 0.28 |
| Lyft both_heavy | 6,722 | 0.534 | 1.507 | 0.204 | $3.52 | $17.02 | 0.21 |
| Lyft Ida (2 dates) | 49,472 | 0.723 | 1.420 | 0.268 | $3.02 | $8.42 | 0.36 |

Lyft's driver share falls from 0.74 (dry) to 0.53–0.61 after prolonged heavy rain; Uber's stays
at 0.82–0.99. In dry weather, 62% of eligible Lyft trips pay exactly the TLC minimum, against 16%
on Uber. Heavy rain lifts many Lyft trips off the floor, but less than Uber
(`share_at_floor` coefficient vs dry, r6_heavy: Uber −0.117, Lyft −0.271).

**Not yet tested:** the Uber − Lyft difference is not a formal cross-model test. The two
models are fit separately on overlapping zones and dates, so their SEs are correlated. The gaps
are large relative to the SEs (e.g. cur_heavy pay gamma 9.97 ± 1.54 vs 2.00 ± 0.45), but a
stacked model with a platform interaction is needed before writing "significantly different."

## 3. Is Lyft cheaper? Normal prices vs surge size

### 3a. Dry-weather rate cards (`output/sum/pay_floor_dry_model_coefs_2021.csv`)

Fit on dry hours only, 2% sample: `y = b_mi*miles + b_min*minutes + 168 hour-of-week dummies`.

| | Fare $/mi | Fare $/min | Mean hour-of-week intercept | Pay $/mi | Pay $/min | Mean pay intercept |
|---|---|---|---|---|---|---|
| Uber | 1.565 | 0.552 | $5.04 | 1.061 | 0.534 | $3.54 |
| Lyft | 1.556 | 0.531 | $4.98 | 1.086 | 0.513 | $1.56 |

Typical-trip predictions (unweighted mean of hour-of-week intercepts):

| Trip | Uber fare | Lyft fare | Gap | Uber pay | Lyft pay | Gap |
|---|---|---|---|---|---|---|
| 3 mi / 15 min | $18.01 | $17.60 | −2.3% | $14.73 | $12.52 | −15% |
| 5 mi / 20 min | $23.90 | $23.37 | −2.2% | $19.52 | $17.25 | −12% |

In normal weather Lyft is only about 2% cheaper for riders; this gap has no SE. Lyft pays about
$2.2 (12–15%) less per trip. Its per-mile and per-minute pay rates match Uber's and sit near the
TLC floor ($1.104/mi, $0.502/min). The gap is in the flat part of pay.

### 3b. Storm surge size

Lyft's storm fare premium is smaller on a typical trip: $4.16 vs $10.72 (cur_heavy), $8.50 vs
$11.96 (r6_heavy), $10.97 vs $14.51 (both_heavy). In descriptive means it is $4.89 vs $11.67,
$12.36 vs $16.94, $17.02 vs $19.75. Lyft's proportional slope (delta) is similar to Uber's
(0.50 vs 0.57 at r6_heavy; 0.75 vs 0.66 at both_heavy). The difference is mainly in the flat part
(gamma), and it is largest in the first heavy hour, when Uber adds a ~$9 flat premium and Lyft about $2.

**Answer to "lower prices or smaller surges?":** mostly smaller surges. Normal prices are close to equal.

## 4. Multi-homing (`output/sum/uber_lyft_vehicle_overlap_2019_2026.tex`)

Source: TLC FHV Base Aggregate Report (2v9c-2k7f) and Industry Indicators (v6kb-cqej);
`code/build/build_multiapp_overlap.py`, `code/analysis/multiapp_overlap.r`. Inclusion–exclusion
on unique dispatched **vehicles** per month. The estimate is bounded before Via's exit (Nov 2021) and exact after.

| Year | Uber veh. | Lyft veh. | On both | Share of Uber | Share of Lyft |
|---|---|---|---|---|---|
| 2021 | 50,694 | 38,351 | 30,804–32,544 | 0.60–0.64 | 0.80–0.85 |
| 2022 | 63,882 | 48,745 | 41,460 | 0.65 | 0.85 |
| 2023 | 69,784 | 55,782 | 47,733 | 0.68 | 0.86 |

Sep 2021 hand check: 34,972–36,637 vehicles on both apps. Most of Lyft's fleet can switch to
Uber within the same hour, so Lyft is exposed to Uber's storm pay premium.

## 5. Storm trips, waits and pay: Lyft relative to Uber

Source: exploratory scripts from session 2026-12-05 (`.claude/logs/2026-12-05-io-question-lyft-uber-storm.md`),
run on `clean_data/zone_hour_panel_trips.parquet` (2021-08-17..09-17), `weather_zone_hour` and
`rain6h_zone_hour_2021`. **These scripts were in the session scratchpad and are not in
`code/`; they must be moved into the repo and re-run before any number here is cited.**

Specification: zone × hour cells with ≥ 3 trips on both platforms; outcome log(Lyft/Uber);
FE zone × hour-of-week + date; trip weights; SEs two-way clustered zone + date.

| Outcome: log(Lyft / Uber) | Current rain ≥ 25 mm | Previous 6 h ≥ 50 mm |
|---|---|---|
| Trips | −0.255 (0.060) | −0.350 (0.122) |
| Wait time | +0.495 (0.132), ≈ +4.7 min | +0.344 (0.076), ≈ +5.0 min |
| Driver pay per trip | −0.154 (0.073) | — |
| Lyft trip share (dry ≈ 0.30) | −4.6 pp | −6.6 pp |

Ida night (1 Sep, 22:00–02:00 local) vs the same hours a week earlier: Lyft share 0.306 → 0.158;
mean wait Uber 5.95 → 12.8 min, Lyft 6.8 → 22.1 min.

Robustness, excluding Ida dates: current ≥ 25 mm trips −0.221 (0.049), wait +0.669 (0.083) both
hold; the r6 ≥ 50 mm trip effect loses significance (768 obs).

**Why this points to supply, not demand.** If riders moved from Lyft to Uber, Lyft's waits would
fall relative to Uber's. Instead Lyft's relative trips fall *and* its relative waits rise. That
pattern fits a relative contraction in Lyft driver supply, which matches the lower Lyft pay
premium and the overlap in section 4. It does not show which drivers moved: there is no driver ID.

## 6. Caveats

1. **Few storm dates.** cur_heavy and r6_heavy each cover 10 dates in Jul–Sep 2021, both_heavy
   3; the zone-hour comparison covers about one month. Extending to all 2021 (or 2019–2026)
   rain hours is the main next step.
2. **Completed trips only.** Unmet Lyft requests are invisible, so the Lyft shortfall is a
   lower bound on lost Lyft demand.
3. **Composition.** Lyft trips are relatively longer in heavy rain (+15% miles), so raw
   fare-per-mile comparisons across platforms are confounded. The premia above compare each
   trip with its own dry-weather prediction, which handles this.
4. **Vehicles, not drivers,** in the multi-homing numbers (drivers per vehicle ≈ 1.02).
5. **Lyft's smaller surge may not be a strategy to win riders.** It could also come from Lyft's
   2021 Prime Time algorithm or slower price updating. The data show the outcome (lower storm
   prices, longer waits, lost share), not the intent.
6. **No direction is assumed for revenue.** Lyft's smaller surge plus lost volume means lower
   storm revenue relative to Uber in these cells, but no revenue regression has been run here.

## 7. Tests still needed before this goes in a paper

- Stacked Uber + Lyft Test B with platform × state × (gamma, delta) interactions and a Wald test
  of equal pass-through (pay premium / fare premium) across platforms.
- Dry-weather fare gap with SEs (platform dummy in the dry model, or OD-pair FE).
- Move the 2026-12-05 Lyft/Uber zone-hour scripts into `code/analysis/`, re-run on full-year 2021,
  and write the table to `output/reg/`.
- Event-study form (hours relative to heavy-rain onset) for log(Lyft/Uber) trips and waits.

---

## 8. Trip counts, shares and engaged driver time by platform (added 2026-12-13)

Exploratory; scripts are in the session scratchpad (`platform_trips_rain.r`, `platform_busy_rain.r`),
**not in `code/`**. Data: `clean_data/zone_hour_panel_trips.parquet`, 2021-08-17..09-17, 261 zones ×
768 hours, balanced (a missing platform-cell = 0 trips). Rain states as in section 1, reference = dry.
PPML on counts, FE zone × hour-of-week + date, SEs two-way clustered zone + date. Percent = exp(b) − 1.

Cells: dry 159,826 (32 dates); cur_heavy 390 (4 dates); r6_heavy 2,226 (5); both_heavy 324 (3).
Raw Lyft share of Uber + Lyft trips: dry 0.298; cur_heavy 0.275; r6_heavy 0.274; both_heavy 0.227.

| Outcome | cur_heavy | r6_heavy | both_heavy |
|---|---|---|---|
| Uber trips | +24.7%*** (b 0.221, SE 0.038) | +1.9% (0.019, 0.043) | +3.0% (0.030, 0.051) |
| Lyft trips | −5.3% (−0.054, 0.056) | −22.8% (−0.259, 0.166) | −42.8%*** (−0.559, 0.164) |
| Total trips (Uber + Lyft) | +14.9%*** (0.139, 0.038) | −6.1% (−0.063, 0.056) | −12.5%* (−0.134, 0.066) |
| Lyft share (pp, OLS, trip-weighted) | −5.7*** (0.7) | −6.0 (3.1) | −12.1*** (1.5) |
| Uber engaged minutes (trips × trip time) | +33.6%*** (0.290, 0.064) | +23.1%*** (0.208, 0.046) | +17.1%*** (0.158, 0.040) |
| Lyft engaged minutes | +11.9%** (0.112, 0.042) | −7.0% (−0.073, 0.164) | −25.5%* (−0.294, 0.114) |
| Mean wait, Uber (dry 5.96 min) | 8.58 | 11.4 | 10.8 |
| Mean wait, Lyft (dry 6.74 min) | 14.1 | 14.4 | 18.0 |

Without date FE (zone × hour-of-week only) the story is the same: both_heavy Uber +0.5%,
Lyft −41%, total −13%; r6_heavy Uber −14.5% (ns), Lyft −31%**, total −20%***.

Ida night, citywide, 21:00–02:00 local vs the same hours a week earlier: Uber 59,906 → 61,637
(+2.9%); Lyft 26,326 → 14,260 (−45.8%); total 86,232 → 75,897 (−12.0%); Lyft share 0.305 → 0.188.
(The 22:00–02:00 window in section 5 gives 0.158.)

Reading:
- When heavy rain starts (`cur_heavy`), trips rise and Uber completes almost all of the extra trips.
- In prolonged or extreme rain, total trips fall. The fall is almost entirely lost Lyft trips;
  Uber's trip count does not rise to absorb them. On Ida night Uber added about 1,700 trips while
  Lyft lost about 12,000.
- Waits rise on both platforms, so both are short of drivers, Lyft much more so.
- Uber's engaged driver time rises 17–34% in every heavy state. Lyft's falls 25% in the
  heaviest rain even though its waits nearly triple. With riders waiting, Lyft drivers who stayed
  online would be busier, not less busy, so Lyft driver hours fell. Uber's rise fits added drivers
  (multi-homers switching, or Uber-only drivers logging on) but also fits the same drivers being busier.
  Idle time is not observed, so the two cannot be told apart.

## 9. Full-year 2021 re-run (in the repo; supersedes the section 8 numbers)

Code: `code/build/build_platform_zone_hour_2021.py` → `clean_data/platform_zone_hour_2021.parquet`
(4,553,280 rows; Uber 125.1M, Lyft 47.5M, Via 0.43M trips; 2021 monthly totals 11.5–16.4M);
`code/analysis/platform_storm_trips.r` → `output/reg/platform_storm_trips_2021.tex`,
`output/reg/platform_storm_trips_2021_excl_ida.tex`, `output/sum/platform_storm_trips_2021_{coefs,states,ida_night}.csv`.
Same specification as section 8: balanced zone × hour grid with zero-trip cells, PPML, FE zone ×
hour-of-week + date, SEs two-way clustered by zone and date. Weather-gap cells dropped (0.89% of trips);
DST fall-back hour dropped (54,949 trips).

**There are still few storms.** All of 2021 has 16 heavy-rain dates, and two storms dominate them:

| State | Cells | Dates | From Ida (1–2 Sep) | From Henri (21–22 Aug) |
|---|---|---|---|---|
| both_heavy | 325 | 4 | 248 (76%) | 80 |
| cur_heavy | 494 | 12 | 251 (51%) | 133 |
| r6_heavy | 2,600 | 13 | 1,396 (54%) | 840 |

Dry baseline (364 dates): Lyft share 0.274; mean wait Uber 5.38 min, Lyft 6.18 min.

Percent changes vs dry (exp(b) − 1); share in percentage points; wait in log points.
\*\*\* p<0.01, \*\* p<0.05, \* p<0.1.

| Outcome | cur_heavy, all | cur_heavy, excl. Ida | r6_heavy, all | r6_heavy, excl. Ida | both_heavy, all | both_heavy, excl. Ida (≈ Henri) |
|---|---|---|---|---|---|---|
| Uber trips | +22.2%*** | +25.1%*** | +5.5% | +4.4% | +2.0% | +9.4%*** |
| Lyft trips | +1.1% | +10.6%*** | −15.4% | +1.8% | −38.4%*** | −17.9%*** |
| Total trips | +15.8%*** | +20.7%*** | −1.0% | +3.9% | −10.9%* | +0.2% |
| Uber engaged min | +33.8%*** | +21.1%*** | +27.4%*** | +16.3%** | +17.1%*** | +5.6% |
| Lyft engaged min | +18.8%*** | +24.4%*** | +1.2% | +20.6%** | −19.0%* | −2.4% |
| Lyft share (pp) | −3.7*** | −2.4* | −4.8* | −0.7 | −9.9*** | −5.9*** |
| log(Lyft/Uber wait) | +0.42*** | +0.55*** | +0.34*** | +0.36*** | +0.54*** | +0.71*** |

Ida night, 21:00–02:00 local vs the same hours a week earlier: Uber 63,318 → 63,758 (+0.7%);
Lyft 27,347 → 14,661 (−46%); total −13.5%; Lyft share 0.302 → 0.187; mean wait Uber
6.0 → 11.6 min, Lyft 6.6 → 17.1 min.

Reading:
1. **Lyft's relative wait rises in every heavy-rain state, with or without Ida** (+34 to +71 log
   points). This is the most robust result: in heavy rain Lyft is shorter of drivers than Uber.
2. **Lyft's share falls in every state** (by 2–10 pp). The fall is significant in the heaviest
   state both with and without Ida.
3. **Whether Uber absorbs the lost Lyft trips depends on the storm.** In Henri's heaviest hours
   (both_heavy excl. Ida), Lyft trips fall 18%, Uber trips rise 9%, and total trips do not change.
   That is what riders switching from Lyft to Uber would look like. On Ida, Uber trips stay flat,
   Lyft trips fall 38–46%, and total trips fall 11–14%. Those Lyft trips are lost, not moved.
4. **Lyft driver hours fall only on Ida.** Excluding Ida, Lyft's engaged minutes rise in heavy rain
   (+21–24% in cur and r6). Its waits still rise relative to Uber's, so in ordinary storms Lyft gains
   less capacity than its demand, rather than losing drivers. The fall in Lyft engaged time
   (−19%, p ≈ 0.07) comes from Ida alone.
5. With 4 dates in both_heavy (in effect, Ida and Henri), the "excl. Ida" column is close to a
   single-storm estimate. Treat it as two case studies, not a general elasticity.
