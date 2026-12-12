# Verification, Quality Gates, and Orchestration

Merged from the former `orchestrator-research.md`, `verification-protocol.md`, and
`quality-gates.md` (2026-12-03) to cut always-loaded context.
**Never mark a task done without running the code and confirming expected output.**

## After a plan is approved: the loop

Implement autonomously; surface only genuine decision points.

1. **Implement** plan steps in order.
2. **Run** end-to-end:
   - Python: `"Z:/ek559/nys_algal_bloom/NYS algal bloom/code2/Scripts/python.exe" code/build/<script>.py`
   - R: `"C:/Program Files/R/R-4.6.1/bin/Rscript.exe" --vanilla code/analysis/<script>.r`
3. **Check** — exit 0; expected file exists in `clean_data/` or `output/`; row counts
   plausible (not 0, not suspiciously small); no NaN in key columns (`pu_zone_id`,
   `datetime_hour`, fare/pay, precip); `datetime_hour` tz-aware America/New_York. If the
   output is consumed by R, load it in R and run `str(df)`: `datetime_hour` must be POSIXct
   with `tzone = "America/New_York"` and `pu_zone_id` integer.
4. **Fix** — diagnose → fix → re-run. Max 3 fix loops, then surface to the user.
5. **Score** against the gates below. ≥ 80 → present summary. < 80 → fix critical issues,
   re-run, re-score (max 3 rounds), then present with remaining issues listed.

**"Just do it" / "handle it" / "go ahead":** skip the final approval pause, run the full
loop, and present a summary (output path, row counts, quality score). Still stop at the
decision points below.

## Decision points — stop and ask

- Fix loop hits 3 iterations without resolving the error
- Output row count is 0 or implausibly small (likely a merge or filter failure)
- The weather merge and the trip data disagree about when the storm hit
- A download would exceed a few GB, or an operation would take > 10 minutes
- A file that should not be overwritten exists at the output path
- The Chicago data does not support the fare comparison Design 3 assumes — report what the
  schema actually offers rather than proceeding on the assumption

## Hard gates (block completion if any fail)

- Script exits non-zero; output file missing; output row count is 0
- `datetime_hour` loads in R as UTC or timezone-naive → fix the Python writer
- Peak-rainfall hour does not fall on the evening of 2021-09-01 **local** time → the
  weather merge is off by the UTC offset; fix it
- Duplicate `(pu_zone_id, datetime_hour, platform)` keys

## Panel sanity checks (every rebuild of `zone_hour_panel.parquet`)

- **Coverage:** ~262 usable zones × 24 h × N days; date range matches the window. A
  zone-hour count far below `n_zones × n_hours` means the panel is unbalanced — decide
  explicitly whether zero-trip hours are present as zeros or absent, and document it.
- **Timezone:** maximum-rainfall hour on the evening of 2021-09-01 local time.
- **Fare:** median `fare_per_mile` in a normal pre-storm hour is a few dollars. Near zero
  or in the hundreds means a unit or filter error.
- **Driver share:** `driver_share` broadly 0.6–0.9. Values > 1 or < 0.2 en masse mean the
  fare/pay columns are misaligned.
- **Trip totals:** monthly count on the order of 15–25M. An order of magnitude off means a
  filter dropped or duplicated data.

## LaTeX table checks (every `.tex` in `output/reg/`)

1. Column headers identify the design (within-city DiD, before/after, Chicago DiD) and the
   sample (all zones / excl. airports / by borough)
2. Plausible N in the footnote; no `\undefined` or `??`; coefficient cells non-trivially
   non-zero
3. Clustering level and event-study reference period stated in the notes
4. Volume, price, and revenue outcomes reported together, not in isolation
5. Stars legend correct (*** p<0.01, ** p<0.05, * p<0.1); compiles without errors or
   overfull hboxes; if embedded in a paper, no `??` references

## Econometric sanity checks

- **Do not flag a coefficient for its sign.** Both directions of the revenue effect are live
  hypotheses. Flag implausible *magnitudes* (e.g. a 40× price increase). Spot-check one
  coefficient's magnitude after every regression script.
- The **event study is reported before** any single-coefficient DiD, with an explicit
  reference period. Pre-period leads are shown, not hidden: a pre-landfall spike is a
  substantive finding (anticipatory demand) and must be modeled explicitly rather than
  absorbed into `post_ida` — say so in the write-up.
- Continuous-exposure and binary-`affected` versions give the same qualitative story; if
  they diverge, investigate the tercile cut before reporting either.
- Placebo events (Tropical Storm Henri, 2021-08-21/22; matched non-storm weeks) show
  substantially smaller effects.
- Report **volume, price, and revenue together** — revenue without its decomposition is
  incomplete.
- Keep **transfers** (higher fares on trips that still happened), **deadweight loss**
  (foregone trips), and **driver risk compensation** separate in every welfare statement.
  Never sum them into a single "consumer loss" number.

## Quality gates

| Score | Gate | Meaning |
|-------|------|---------|
| 80 | Commit | Runs correctly, structurally sound |
| 90 | Peer-review ready | Clean, reproducible, matches spec |
| 95 | Excellence | Aspirational; minimal reviewer friction |

**R scripts.**
- 80: runs end-to-end; header block complete; no hardcoded absolute paths; parquet via
  `arrow::read_parquet()` / `arrow::open_dataset()`; names match the glossary; panel
  regressions use `fixest::feols()` with zone and time FE and clustered SEs.
- 90 adds: cross-language schema check (`datetime_hour` tz-aware America/New_York); event
  study with explicit reference period before any single-coefficient DiD; `feols()` formula
  objects named and reusable; clustering level in table notes; non-obvious steps commented;
  output files exist and are non-trivially non-zero.

**Python scripts.**
- 80: runs end-to-end with the full venv path; header block complete; outputs to
  `clean_data/` (`raw_data/` writes only in registered download folders); parquet writes use
  `engine="pyarrow"`, `index=False`; column selection and row filters pushed into the HVFHV
  read; timestamps handled with an explicit timezone.
- 90 adds: UTC → America/New_York done once, at the documented boundary, and asserted; CRS
  logged and asserted before every spatial join; gridded weather aggregated to zones by area
  weighting (method stated in a comment); `df.dtypes` printed before the final write; row
  count, date range, and zone count validated after write; existing output warned before
  overwrite; downloads resume-safe and report size before starting.

**Analysis panels.**
- 80: `(pu_zone_id, datetime_hour, platform)` unique; date range and zone coverage match the
  window; no NaN in key columns.
- 90 adds: peak rainfall on the evening of 2021-09-01 local time; zero-trip zone-hours
  handled explicitly; `fare_per_mile` and `driver_share` medians plausible; trip totals within
  an order of magnitude of the published TLC monthly counts.

**LaTeX tables.**
- 80: table checks 1–2 above.
- 90: all five table checks.
