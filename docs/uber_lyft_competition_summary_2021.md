# How Uber and Lyft compete in heavy rain: 2021 findings and how each was tested

*Saved 2026-12-13. Full numbers: `docs/uber_lyft_storm_competition_evidence.md` (sections 1–4, 9).
Heavy rain = current hour ≥ 25 mm, or previous 6 h ≥ 50 mm; dry = both < 0.1 mm.*

## 1. Normal weather: same fares, Uber pays drivers more
- **Fares nearly identical:** $18.01 (Uber) vs $17.60 (Lyft) for a 3 mi / 15 min trip.
- **Uber pays drivers about $2.20 more per trip** ($14.73 vs $12.52). Per-mile and per-minute pay
  rates are the same on both apps; the gap is in the flat amount added per trip.
- **Driver share of fare:** 0.88 Uber vs 0.74 Lyft. 62% of eligible Lyft trips pay exactly the
  legal minimum, against 16% on Uber.

**How tested:**
- **Fares and pay:** for each platform, a regression of fare (and separately driver pay) on miles,
  minutes and hour-of-week dummies. Data: dry hours in Jul–Sep 2021, excluding the Henri and Ida
  dates, using a 2% sample of trips that qualify for the TLC minimum. The typical-trip figures are
  predictions from those coefficients. There are no standard errors, so the 2% fare gap is untested.
- **Driver share and minimum-pay shares:** simple averages over all Jul–Sep 2021 trips by platform.
  "At the minimum" means pay within 1% (or 5¢) of the TLC minimum, computed from each trip's miles
  and minutes.

## 2. Heavy rain: Lyft surges less and passes less of it to drivers
- **Riders' fares rise roughly in proportion to the trip's normal fare** (50–75¢ per $1 after
  prolonged rain). **Drivers' pay rises much less** (8–19¢ per $1).
- **Lyft's surge is smaller:** $3.50–6.60 less than Uber's on an $18 trip. In the first heavy hour
  Uber adds about $9 on top, Lyft about $2.
- **Uber passes 64–88% of its fare surge to drivers; Lyft passes 24–42%.** Lyft drivers' share of
  the fare falls to 0.53–0.61; Uber's stays at 0.82–0.99.

**How tested:**
- **Step 1, the premium on each trip:** each Jul–Sep 2021 trip gets a "normal" fare and pay
  predicted by the dry-weather model in result 1. The premium is actual minus normal.
- **Step 2, the regression:** trips are grouped into cells of pickup zone × date × rain state ×
  size class (20 equal-sized groups by predicted normal pay). The premium is regressed on the normal
  fare (or pay), with a separate intercept and slope for each heavy-rain state. The intercept is the
  flat dollar amount; the slope is the extra premium per $1 of normal fare.
  - Controls: pickup zone, month and day of week.
  - Cells are weighted by trips; standard errors are clustered by zone and by date.
  - Uber and Lyft are run separately.
  - Separate tests check "the slope is zero" (a flat add-on) and "the intercept is zero" (a pure
    multiplier).
- **Pass-through:** the pay premium divided by the fare premium, both evaluated at a typical trip.
  The storm driver shares are simple averages.
- **Not yet tested:** whether Uber and Lyft differ significantly. That needs one combined
  regression with a platform interaction.

## 3. Drivers can switch
- **In 2021, 80–85% of Lyft's vehicles and 60–64% of Uber's also worked the other app.**

**How tested:** a count, not a regression. TLC publishes monthly unique vehicles for each company
and for the whole industry. Vehicles on both apps = Uber + Lyft + Via + Juno − industry total.
While Via still operated (until Nov 2021) this gives a range rather than an exact count. The counts
are vehicles, not drivers.

## 4. What happens to trips and waits

| | First heavy hour | Both, all 2021 | Both, excl. Ida (≈ Henri) |
|---|---|---|---|
| Uber trips | +22% | +2% (ns) | +9% |
| Lyft trips | +1% (ns) | −38% | −18% |
| Total trips | +16% | −11% (p ≈ 0.08) | 0% |
| Lyft share (dry 0.27) | −3.7 pts | −9.9 pts | −5.9 pts |
| Lyft wait relative to Uber | +0.42 log | +0.54 log | +0.71 log |

"Both" = heavy rain in the current hour and over the previous 6 hours.

- **Lyft's waits rise relative to Uber's in every kind of heavy rain** (heaviest rain: 18.2 vs
  11.2 min; dry: about 6 on both).
- **Lyft's share of trips falls in every heavy-rain category.**
- **The Lyft shortfall comes from missing drivers, not departing riders.** Lyft's trips fall *and*
  its waits rise.
- **Whether Uber absorbs the lost riders depends on the storm.** In Henri it did; total trips
  didn't change. On Ida night it didn't: Uber +0.7%, Lyft −46%, total −13.5%.
- **Lyft lost driver hours only during Ida.** In other storms, its minutes with passengers rose 21–24%.

**How tested:**
- **Data:** every pickup zone × hour of 2021 (261 zones), with zero trips filled in where a
  platform had none. Each zone-hour is matched to its own radar rainfall.
- **Trip counts and minutes with passengers:** Poisson regressions of Uber trips, Lyft trips, total
  trips, and minutes with passengers on each platform. The explanatory variables are dummies for the
  three heavy-rain states. Controls: zone × hour-of-week (each zone's normal weekly pattern) and date
  (citywide shocks that day). Standard errors are clustered by zone and by date. A coefficient b
  means a 100 × (eᵇ − 1)% change vs dry.
- **Lyft share:** the same regression with Lyft's share of Uber + Lyft trips as the outcome, using
  ordinary least squares weighted by trips.
- **Relative wait:** the same controls, with log(Lyft average wait ÷ Uber average wait) as the
  outcome. Wait = pickup time minus request time, using only zone-hours with at least 3 trips on
  each app.
- **Excluding Ida:** all of the above re-run without Sep 1–2. The heaviest category is then
  essentially Henri.
- **Ida night:** raw citywide totals for 9 pm – 2 am on Sep 1–2, against the same hours one week
  earlier.
- **Supply vs demand:** not a separate test. It is a reading of the trip and wait results together:
  if riders were leaving Lyft, its waits would get shorter.

Code: `code/build/build_platform_zone_hour_2021.py`, `code/analysis/platform_storm_trips.r`
(result 4); `code/build/build_pay_floor_cells.py`, `code/analysis/driver_pay_floor_surge.r`
(results 1–2); `code/build/build_multiapp_overlap.py`, `code/analysis/multiapp_overlap.r` (result 3).

## The overall picture
Uber competes for drivers with higher pay and a larger share of the surge. Lyft charges similar
normal fares, surges less, and keeps more of the surge. In storms Lyft ends up shorter of drivers,
so it rations rides by longer waits and loses trips. Uber absorbed the lost Lyft riders in Henri but
not in Ida.

## Limits
- **Few storms.** There are 16 heavy-rain dates, and Ida and Henri dominate them.
- **Drivers switching apps is inferred, not observed.** There is no driver ID.
- **Only completed trips are in the data.**
- **The Uber–Lyft gaps in results 1–2 still need formal tests.**
- 2019–2026 extension planned, not run: `.claude/plans/platform-storm-trips-2019-2026.md`.
