# Plan: Resolve the weather-match gate failure in the pay-floor build

Written 2026-12-03. Follows on from `.claude/plans/driver-pay-floor-and-additive-surge-test.md`
(decision point §6.3 was triggered). Branch: `driver-pay-floor-test`.

---

## 1. The problem

`code/build/build_pay_floor_cells.py` stopped on July 2021 with no outputs written:

- 503,887 of 14,882,780 kept trips (3.39%) have no `precip_mm` or `rain6h_mm`.
- The parent plan requires at least 98% matched, so the build asserted and stopped.

**Cause: an upstream gap, not a join bug.**
- The MRMS panel has whole-city missing hours: 12 in July and 8 in September for `precip_mm`.
  August has none.
- `rain6h_mm` requires at least 5 of the 6 previous hours. It therefore inherits those gaps and
  widens them, to 19 hours in July and 14 in September.
- `build_od_weather_cells.py` hit the same July gap and turned its gate into a warning.

**Why raising the threshold is not enough.** Radar mosaics have outages during severe
convection. This test depends on a few heavy-rain hours, so where the gaps fall matters more
than how many there are.
- **Ida:** if a gap falls in the Ida `during` window, or in the 6 hours after it that feed
  `rain6h_mm`, dropping it removes exactly the observations the test needs. It would also
  bias the `cur_heavy`, `r6_heavy` and `ida_during` comparisons toward hours where the radar
  kept working.
- **Elsa:** the July gaps matter only if they fall on Elsa's rain (about 8–9 July 2021).
- **Dry hours:** if every gap is dry, dropping those trips is harmless. The loss only thins
  the dry baseline slightly.

---

## 2. Step 0: fix the hooks first

The hook commands in `.claude/settings.json` call `.claude/hooks/*.py` by a relative path.
When the shell's working directory moved to `code/build`, every tool call failed, including
`Read`.

- There are six hook commands in `.claude/settings.json` (lines 9, 18, 29, 39, 49, 59 as of
  2026-12-03): `protect-raw-data.py`, `read-guard.py`, `verify-reminder.py`, `log-reminder.py`,
  `pre-compact.py`, and `bash .claude/hooks/notify.sh`.
- Replace each relative `.claude/hooks/...` path with the absolute project path. Do not rely on
  `$CLAUDE_PROJECT_DIR`: whether it expands depends on which shell runs the hook on Windows.
  The Python path in the same command is already absolute. For example:
  ```json
  "command": "\"Z:/ek559/nys_algal_bloom/NYS algal bloom/code2/Scripts/python.exe\" \"Z:/ek559/fhv_extreme_weather/.claude/hooks/read-guard.py\""
  ```
  and `"bash \"Z:/ek559/fhv_extreme_weather/.claude/hooks/notify.sh\""`.
- Show the user the diff and wait for approval before saving, because it changes the safety
  hooks.
- **Test it:** run `cd /z/ek559/fhv_extreme_weather/code/build && pwd` in Bash, then make a `Read`
  call. Both must succeed. Then `cd /z/ek559/fhv_extreme_weather` to return to the root. If the
  `Read` fails, revert the change and tell the user.
- Never `cd` into a subfolder in a tool call. Pass paths as arguments, or run Python with the
  project root as the working directory.
- Session log: check whether `.claude/logs/2026-12-03-driver-pay-floor-test.md` contains the
  blocker entry. If it is missing, add it.

---

## 3. Step 1: find where the gaps fall (diagnostic only, no trip data)

Write a diagnostic in `code/build/diagnose_weather_gaps.py`, or run it inline. It writes nothing
to `clean_data/`.

1. Build the (zone, naive local hour) lookup exactly as `build_pay_floor_cells.build_lookup()`
   does, for July–September 2021.
2. List every hour in which at least one zone has a missing `precip_mm` or `rain6h_mm`. For
   each hour, record:
   - how many zones are missing;
   - whether `precip_mm`, `rain6h_mm`, or both are missing.
3. Join ASOS hourly rainfall to each gap hour.
   - **Use `raw_data/weather/asos/asos_nyc_2019_2026.csv`, not `asos_nyc_2021.csv`.** The 2021
     file starts on 2021-08-14 and has no July data.
   - Columns are `station,valid,tmpf,sknt,gust,p01i,vsby`. Stations: `NYC` (Central Park),
     `LGA`, `JFK`, `EWR`.
   - `valid` is UTC. Convert it exactly as `code/build/define_event_windows.py` does (lines
     44–51): `tz_localize("UTC")`, `tz_convert("America/New_York")`, `floor("h")`. Then drop
     the tz label to match the naive TLC wall clock. State this in a comment.
   - `p01i` is in inches, and `M` means missing. **Do not fill `M` with 0 for this test.**
     (`define_event_windows.py` fills it with 0 because it looks for the peak. Here a missing
     value must not count as dry.)
   - For each gap hour, record the number of stations reporting and the maximum `p01i` across
     stations.
4. Add an MRMS neighbour check: the citywide maximum `precip_mm` in the nearest non-missing
   hour before and after each run of consecutive gap hours.
5. Flag gap hours that fall in these protected sets. Read the Ida times from
   `clean_data/ida_event_windows.json`; do not hardcode them. Here `start` and `end` are
   `windows.during`, which is end-exclusive (17:00 1 Sep to 02:00 2 Sep).
   - A missing `precip_mm` hour in `[start − 6 h, end)`. These hours feed both current-hour
     rain and `rain6h_mm` inside the window.
   - A missing `rain6h_mm` hour in `[start, end + 6 h)`.
   - Elsa: any gap hour on 2021-07-08 or 2021-07-09.
   - Henri: any gap hour on 2021-08-21 or 2021-08-22. This is a sanity check; August should
     have no gaps.
6. Trips lost per month. July is already known from the failed build: 503,887 of 14,882,780
   (3.386%). For September, sum `n_trips` over the gap hours from the existing
   `clean_data/od_weather_cells_2021/cells_2021-09.parquet`, matching on `datetime_hour` and
   `pu_zone_id`. Read only those two columns plus `n_trips`; no raw scan is needed.
7. Print a table with these columns: gap hour (local), zones missing, which variable is
   missing, ASOS stations reporting, ASOS max `p01i`, MRMS neighbour max, protected-set flag.
   Paste it into the session log.

**Classifying each gap hour:**
- **dry:** at least 2 stations report, every reported `p01i` is below 0.01 in, and both MRMS
  neighbours are below 0.1 mm.
- **wet:** any station reports `p01i` ≥ 0.01 in, or an MRMS neighbour is ≥ 1 mm.
- **unknown:** anything else, for example fewer than 2 stations reporting. Treat unknown as
  wet when choosing a branch.

---

## 4. Step 2: decide which branch applies

### Branch A — every gap is dry and none touches Ida
Condition: every gap hour is classified **dry**, and none is in an Ida protected set.

Change `build_pay_floor_cells.py`:
- In `prepare_month()`, replace the single line
  `assert miss_share < 0.02, f"weather match failure: ..."` with two checks:
  - **Warning gate:** print a WARNING if a month loses 2–5% of trips; assert if it loses
    more than 5%.
  - **Hard gate:** in `build_lookup()`, assert that the lookup has no missing `precip_mm` in
    `[start − 6 h, end)` and no missing `rain6h_mm` in `[start, end + 6 h)`. Pass `during` into
    `build_lookup()` to do this. This makes the Ida protection permanent rather than a
    one-off check.
- Keep writing the per-month `missing_weather` row to the attrition CSV. The build already
  does this.
- Add a header comment that cites the diagnostic and lists the gap hours.
- Add one sentence to the table notes in `driver_pay_floor_surge.r`, for example: "Trips in
  N whole-city MRMS gap hours, all dry at ASOS stations, are excluded (X% of trips)."
- Log the decision.

### Branch B — some gap is wet or touches Ida
**Stop and ask the user before changing anything.** Options to present:
1. Fill the citywide gap hours upstream. **Stage IV has not been downloaded**
   (`raw_data/weather/stage_iv/` does not exist). Before proposing a source, check two things:
   - whether `raw_data/weather/mrms/` holds a second MRMS product for the gap hours
     (`weather_zone_hour.parquet` has an `mrms_product` column, so the panel may already mix
     products);
   - the size of a Stage IV download for just the gap hours, clipped to the NYC box in
     `raw_data/weather/nyc_crop_box.json`.
   Fall back to ASOS only as a last resort: four stations cannot represent zone-level rain.
   - This is a pipeline-step change to `build_weather_panel.py` and `build_rain6h_lookup.py`.
   - It needs a plan and the user's approval to overwrite `clean_data/weather_zone_hour.parquet`
     and `clean_data/rain6h_zone_hour_2021.parquet`.
   - It would also update the existing OD cells, so `driver_share_weather_bins.r` results
     would change.
2. Partial classification: assign a state when the available data already decide it. For
   example, a trip with `precip_mm` ≥ 25 is at least `cur_heavy` even if `rain6h_mm` is
   missing. This saves little and complicates the state definitions.
3. Drop the affected months, for example run August–September only. This weakens Elsa
   support and makes `r6_heavy` thinner.

---

## 5. Step 3: re-run the parent plan

After Branch A is applied, or after the user chooses a Branch B option:

1. Run the build. It is already cost-approved for July–September:
   `"Z:/ek559/nys_algal_bloom/NYS algal bloom/code2/Scripts/python.exe" code/build/build_pay_floor_cells.py --months 07,08,09`
   - Run it in the background and log to the scratchpad.
   - None of the outputs exist yet, so `--force` is not needed.
2. Check the parent plan's remaining decision points:
   - the floor mass point lies in [0.97, 1.03] for Uber and Lyft;
   - there are at least 2 distinct dates in `cur_heavy` and in `r6_heavy` for each platform.
3. Run `code/analysis/driver_pay_floor_surge.r`, which is untested so far. Fix it until it runs,
   with at most 3 fix loops.
4. Finish the verification in the parent plan's §7 and the final summary in its §8.

---

## 6. Files

| Action | Path |
|---|---|
| edit (Step 0, after showing the user the diff) | `.claude/settings.json` |
| new (Step 1) | `code/build/diagnose_weather_gaps.py` |
| edit (Branch A only) | `code/build/build_pay_floor_cells.py`, `code/analysis/driver_pay_floor_surge.r` |
| edit only with user approval (Branch B, option 1) | `code/build/build_weather_panel.py`, `code/build/build_rain6h_lookup.py` |
| read only | `raw_data/weather/asos/asos_nyc_2019_2026.csv`, `clean_data/weather_zone_hour.parquet`, `clean_data/rain6h_zone_hour_2021.parquet`, `clean_data/ida_event_windows.json`, `clean_data/od_weather_cells_2021/` |

Do not overwrite anything in `clean_data/` without the user's confirmation.
