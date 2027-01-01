# Plan: rain-intensity table (5 categories) for fare, driver pay and pay / fare, 2021

**Implementer:** Sonnet. **Written:** 2027-01-01. Read `CLAUDE.md` and `.claude/rules/*.md` first.
The code in the appendix was run on a subsample, and the table and paper text below were compiled in a scratch copy of the paper. Copy them exactly; do not rewrite them.

## Context

Table 1 of `docs/riders_on_the_storm.tex` (`tab:rain_main`) uses a yes/no rain indicator, which mostly captures light rain. The user wants the effect of different amounts of rain on the same outcomes, with the top category being the rain seen in Hurricane Ida and Tropical Storm Henri. The result is a new table in the paper, in the style of Table 1.

## Design

Same sample, controls, fixed effects, weights and clustering as Table 1. Only the rain variables change: four dummies at the origin (pickup hour) and four at the destination (dropoff hour), each also interacted with Uber. No rain is the omitted category.

Support in the full 2021 sample, already counted (trips with **both** ends in the category):

| # | Category | mm in the hour | Trips | Dates | On Ida/Henri dates |
|---|---|---|---|---|---|
| 0 | No rain (omitted) | < 0.1 | 151,450,448 | 365 | 0.8% |
| 1 | Light | 0.1 to < 2.5 | 7,393,528 | 184 | 3% |
| 2 | Moderate | 2.5 to < 7.6 | 1,442,253 | 100 | 9% |
| 3 | Heavy | 7.6 to < 25 | 394,419 | 46 | 42% |
| 4 | Extreme | >= 25 | 56,548 | 11 | 92% |

- 0.1 is the paper's existing rain cut. 2.5 and 7.6 are the usual light/moderate/heavy limits (0.1 and 0.3 inch per hour).
- 25 is chosen so that the top category is almost entirely Ida (1-2 Sep) and Henri (21-23 Aug). It is defined by rainfall, not by storm date, so the other 8% comes from other downpours, and lighter hours of Ida and Henri fall in lower categories.
- Table rows: origin + destination effect for each category, for Lyft, Uber and Uber - Lyft. Table 1 also lists separate origin, destination, miles and minutes coefficients. With four categories that would not fit on a page, so those go in the CSV.

## Files

| File | Change |
|---|---|
| `code/analysis/fare_pay_rain_uber_lyft.r` | add spec `bins` and mode `bins_table`; reuses `stream_fe()`, `lin()`, `guard()`, and `wrap_for_beamer()` from `fhv_reg.r` |
| `output/reg/fare_pay_rain_2021/bins_trip.rds`, `bins_dollar.rds` | new |
| `output/reg/fare_pay_rain_bins_2021.tex`, `output/sum/fare_pay_rain_bins_coefs_2021.csv` | new |
| `docs/riders_on_the_storm.tex` | add one subsection and one table |

## Steps

Run from the project root. In each Bash call set `R="/c/Program Files/R/R-4.6.1/bin/Rscript.exe"` and `S=<your session scratchpad>`, written as a `Z:/...` path.

1. **Git.** Run `git status`. The script, its outputs, the paper and the bib have uncommitted changes. List them and ask whether to commit first. Stay on `fare-pay-rain-2021`. Do not commit, push or merge unless asked.
2. **Log.** Create `.claude/logs/YYYY-MM-DD-rain-intensity-table.md`.
3. **Script.** Make the edits in the appendix with the Edit tool. Nothing else in the script changes.
4. **Smoke test** (about 30 seconds; writes only to the scratchpad; run both fits at once):
   ```
   Z=zones=3,15,27,39,51,63,75,87,99,111,123,135,147,159,171,183,195,207,219,231,243,255
   for w in trip dollar; do ( "$R" --vanilla code/analysis/fare_pay_rain_uber_lyft.r fit bins $w months=08,09 $Z out=$S/smoke > "$S/smoke_$w.txt" 2>&1; echo "$w exit $?" ) & done; wait
   "$R" --vanilla code/analysis/fare_pay_rain_uber_lyft.r bins_table $Z out=$S/smoke
   ```
   Must give **1,322,774 cells**; `fare` coefficients `rain_o1` 1.14664, `rain_o4` 9.66598, `rain_o4:uber` 5.88089; `driver_share_dollar` coefficient `rain_o4` -0.14219; and both-ends trips 70,857 / 16,591 / 13,021 / 4,295. If not, the code was copied wrong. "vcov not PSD" warnings are normal here (22 zones only).
   Do not test on a single month without extreme rain: the top dummy is then all zeros and the fit stops with "exactly singular".
5. **Full run.** Two fits at once, started with `run_in_background: true`. Expect roughly 12-20 minutes (one month took 24 seconds per pass; 12 months, 2 passes) and under 1 MB of output. Approval of this plan covers this run. Check first that at least 20 GB of memory is free. Wait for the notification; do not poll.
   ```
   for w in trip dollar; do ( "$R" --vanilla code/analysis/fare_pay_rain_uber_lyft.r fit bins $w > "$S/bins_$w.txt" 2>&1; echo "$w exit $?" ) & done; wait
   ```
   If one fails, read its log and rerun only that one.
6. **Table.** `"$R" --vanilla code/analysis/fare_pay_rain_uber_lyft.r bins_table`
7. **Paper.** Re-read `docs/riders_on_the_storm.tex` first, since the user also edits it. Insert this after the `\end{table}` of `tab:rain_robust` and before `\clearpage`. Keep the file's CRLF line endings.
   ```latex
   \subsubsection{Rain intensity}
   To see how the responses change with the amount of rain, we replace each rain indicator in equations~\eqref{eq:gap} and~\eqref{eq:share} with four indicators for the hourly rainfall in the zone: light (0.1 to 2.5~mm), moderate (2.5 to 7.6~mm), heavy (7.6 to 25~mm), and extreme (25~mm or more). The omitted category is no rain (less than 0.1~mm). The same categories apply to the origin in the pickup hour and to the destination in the dropoff hour, and each is interacted with $Uber_i$. The sample, controls, fixed effects, weights, and standard errors are unchanged. The extreme category is the rainfall seen during Hurricane Ida and Tropical Storm Henri: 92\% of the trips with extreme rain at both ends were on the dates of those two storms. Table~\ref{tab:rain_bins} reports the sum of the origin and destination coefficients for each category.

   \begin{table}[htbp]
   \centering
   \caption{Rain intensity, rider fares, and driver pay, Uber and Lyft, 2021}\label{tab:rain_bins}
   \input{output/reg/fare_pay_rain_bins_2021.tex}
   \end{table}
   ```
   Do not add a discussion of results to the paper; give the results to the user in the report.

## Verification

- Both full fits exit 0 with **103,616,334 cells**, 365 dates and 261 zones. The trip total in the table note is 165,634,390.
- No "vcov not PSD" warning in the full runs. If there is one, say which run.
- Support printed by `bins_table` matches the table above: 7,393,528 / 1,442,253 / 394,419 / 56,548 trips; 184 / 100 / 46 / 11 dates; extreme share 0.92.
- Means match Table 1: 3.960, 0.810, 20.790, 16.830.
- For every row, fare minus pay equals the gap (columns 3 - 4 = 1), up to rounding.
- The light-rain effects are close to Table 1's, since most rain is light.
- Magnitudes are plausible: fare effects up to roughly $20, share effects below 0.3. **Do not flag a sign, or a pattern that does not rise steadily with rain.** Either is a valid result.
- Compile the paper in the scratchpad: copy the `.tex`, `io_short_paper.bib` and the three `output/reg/fare_pay_rain*_2021.tex` tables there, keeping the `output/reg/` path. Run pdflatex, bibtex, pdflatex, pdflatex. Expect no errors, no overfull boxes and no undefined references. Render the table's page and look at it: the table and its note must fit on one page.

After 3 failed fixes on the same problem, stop and ask.

## Report to the user

1. Effects by category on fare, pay, gap and pay / fare, for Lyft, Uber and Uber - Lyft, with SEs.
2. Whether the effects grow with rain, and whether the Uber-Lyft difference does.
3. Limits:
   - The extreme category is 11 dates and mostly two storms, so its standard errors and stars are likely too optimistic.
   - There are no month fixed effects, and heavy rain is concentrated in summer, so season may explain part of the gradient. Offer a month-FE version; do not run it unasked.
   - These are completed trips, with miles and minutes held fixed.
   - This does not estimate surge. Do not call any coefficient "surge".
4. The paper edit is local only. The local copy and the Overleaf/GitHub `main` copy have both changed since they split, so a merge is needed before the table appears in Overleaf. Ask before doing it.

## Do not

- Change the cut points, specification or weights after seeing results.
- Use `force=1`, or overwrite Table 1, Table 2, `clean_data/` or any existing output.

## Appendix: edits to `code/analysis/fare_pay_rain_uber_lyft.r`

**A. Header.** After the line `#          output/reg/fare_pay_rain_2021.tex, output/reg/fare_pay_rain_robust_2021.tex` add:
```r
#          output/reg/fare_pay_rain_bins_2021.tex, output/sum/fare_pay_rain_bins_coefs_2021.csv (mode bins_table)
```
Before the line `#          Add force=1 to overwrite. ...` add:
```r
#          Rscript --vanilla fare_pay_rain_uber_lyft.r fit bins <trip|dollar>, then bins_table [out=output]   (5 rain categories)
```

**B. Constants.** Directly before `WET_MM <- 0.1` add:
```r
bin_specs <- c(bins = "Rain categories")               # fitted separately; reported by mode bins_table, not by mode tables
RAIN_CUTS <- c(0.1, 2.5, 7.6, 25)                      # mm/h lower bounds of rain categories 1-4; below 0.1 = no rain (omitted)
BIN_LABS <- c("Light (0.1--2.5 mm)", "Moderate (2.5--7.6 mm)", "Heavy (7.6--25 mm)", "Extreme (25 mm or more)")
```

**C. `load_cells()`.** Directly before `  if (spec == "no_time") X <-` add:
```r
  if (spec == "bins") {                                # one dummy per rain category and trip end; no rain is omitted
    b <- function(x, end) { k <- findInterval(x, RAIN_CUTS); z <- sapply(1:4, function(j) as.numeric(k == j)); colnames(z) <- paste0("rain_", end, 1:4); z }
    X <- cbind(X[, c("miles", "minutes")], b(d$pu_precip_mm, "o"), b(d$do_precip_mm, "d"))
  }
```

**D. Mode `fit`.** Change `stopifnot(spec %in% names(specs), weight` to:
```r
stopifnot(spec %in% c(names(specs), names(bin_specs)), weight
```

**E. End of file.** Append:
```r

if (mode == "bins_table") {
  tex <- file.path(out, "reg", "fare_pay_rain_bins_2021.tex"); csv <- file.path(out, "sum", "fare_pay_rain_bins_coefs_2021.csv")
  guard(c(tex, csv)); for (d in c("reg", "sum")) dir.create(file.path(out, d), recursive = TRUE, showWarnings = FALSE)
  mt <- readRDS(file.path(rds_dir, "bins_trip.rds")); md <- readRDS(file.path(rds_dir, "bins_dollar.rds"))
  stopifnot(identical(mt$months, md$months), mt$n_cells == md$n_cells)
  # support: trips with BOTH ends in the category, and the dates they fall on
  sup <- do.call(rbind, lapply(mt$months, function(m) {
    open_dataset(sprintf("clean_data/od_weather_cells_2021_v3/cells_2021-%s.parquet", m)) |>
      filter(platform %in% c("Uber", "Lyft"), do_zone_id != 265L, pu_zone_id %in% zones, pu_precip_mm >= 0.1, do_precip_mm >= 0.1) |>
      select(date, n_trips, pu_precip_mm, do_precip_mm) |> collect() |>
      mutate(o = findInterval(pu_precip_mm, RAIN_CUTS), d = findInterval(do_precip_mm, RAIN_CUTS)) |> filter(o == d) |>
      group_by(cat = o, date) |> summarise(trips = sum(n_trips), .groups = "drop") }))
  ev <- as.Date(c("2021-08-21", "2021-08-22", "2021-08-23", "2021-09-01", "2021-09-02"))      # Henri, then Ida (local dates)
  sup <- sup |> group_by(cat) |> summarise(both_trips = sum(trips), both_dates = n_distinct(date), ida_henri_share = sum(trips[date %in% ev]) / sum(trips)) |> as.data.frame()
  stopifnot(nrow(sup) == 4); print(sup)
  sides <- list(origin = "o", destination = "d", both = c("o", "d"))
  one <- function(f, y, k, side, who) {                 # who: lyft = base terms, uber = base + interaction, diff = interaction
    nm <- paste0("rain_", sides[[side]], k); a <- c(if (who != "diff") nm, if (who != "lyft") paste0(nm, ":uber"))
    data.frame(outcome = y, category = k, side = side, term = who, t(lin(f, y, setNames(rep(1, length(a)), a)))) }
  ctl <- function(f, y) do.call(rbind, lapply(c("miles", "minutes"), function(v) rbind(
    data.frame(outcome = y, category = 0, side = v, term = "lyft", t(lin(f, y, setNames(1, v)))),
    data.frame(outcome = y, category = 0, side = v, term = "diff", t(lin(f, y, setNames(1, paste0(v, ":uber"))))))))
  ys <- c("gap", "driver_share_dollar", "fare", "driver_pay"); fit_of <- function(y) if (y == "driver_share_dollar") md else mt
  g <- expand.grid(who = c("lyft", "uber", "diff"), side = names(sides), k = 1:4, stringsAsFactors = FALSE)
  res <- do.call(rbind, lapply(ys, function(y) rbind(do.call(rbind, Map(function(w, s, k) one(fit_of(y), y, k, s, w), g$who, g$side, g$k)), ctl(fit_of(y), y))))
  rownames(res) <- NULL; write.csv(merge(res, sup, by.x = "category", by.y = "cat", all.x = TRUE), csv, row.names = FALSE)
  cell <- function(y, k, s, w) { r <- res[res$outcome == y & res$category == k & res$side == s & res$term == w, ]; stopifnot(nrow(r) == 1)
    st <- if (r$p < .01) "***" else if (r$p < .05) "**" else if (r$p < .1) "*" else ""
    c(sprintf("%.4f$^{%s}$", r$est, st), sprintf("(%.4f)", r$se)) }
  blk <- function(lab, k, s, w) { cs <- lapply(ys, cell, k = k, s = s, w = w)
    c(paste0(lab, " & ", paste(vapply(cs, `[`, "", 1), collapse = " & "), " \\\\"), paste0(" & ", paste(vapply(cs, `[`, "", 2), collapse = " & "), " \\\\")) }
  num <- function(x) format(round(x), big.mark = ",", scientific = FALSE, trim = TRUE)
  panel <- function(w, t) c(sprintf("\\multicolumn{5}{l}{\\emph{%s}} \\\\", t), unlist(lapply(1:4, function(k) blk(BIN_LABS[k], k, "both", w))), "\\midrule")
  body <- c("\\begingroup\\footnotesize\\setlength{\\tabcolsep}{2pt}", "\\begin{tabular}{lcccc}", "\\toprule",
    " & Fare $-$ pay (\\$) & Pay / fare & Fare (\\$) & Driver pay (\\$) \\\\", " & (1) & (2) & (3) & (4) \\\\", "\\midrule",
    panel("lyft", "Lyft: rain at both ends of the trip, relative to no rain"), panel("uber", "Uber: rain at both ends of the trip, relative to no rain"), panel("diff", "Uber $-$ Lyft"),
    "Miles, minutes $\\times$ platform & Yes & Yes & Yes & Yes \\\\",
    "Origin, destination, hour-of-week FE $\\times$ platform & Yes & Yes & Yes & Yes \\\\", "Weight & Trips & Fare dollars & Trips & Trips \\\\",
    sprintf("Mean of outcome & %.3f & %.3f & %.3f & %.3f \\\\", mt$ybar[["gap"]], md$ybar[["driver_share_dollar"]], mt$ybar[["fare"]], mt$ybar[["driver_pay"]]),
    paste0("Cells & ", paste(rep(num(mt$n_cells), 4), collapse = " & "), " \\\\"), "\\bottomrule", "\\end{tabular}", "",
    paste0("\\par\\footnotesize ", sprintf("Uber and Lyft trips in 2021 within New York City, %s trips in %s cells (platform, origin, destination, pickup hour, dropoff hour). ", num(mt$n_trips), num(mt$n_cells)),
      "Rain categories are radar rainfall in the zone during the pickup hour (origin) or dropoff hour (destination); the omitted category is no rain (less than 0.1 mm). Each category includes its lower bound. Each entry is the sum of the origin and destination coefficients for the same category. ",
      sprintf("Trips with both ends in the category: %s (light), %s (moderate), %s (heavy), %s (extreme). ", num(sup$both_trips[1]), num(sup$both_trips[2]), num(sup$both_trips[3]), num(sup$both_trips[4])),
      sprintf("The extreme trips fall on %d dates, and %.0f\\%% of them are on the dates of Tropical Storm Henri (21--23 August) or Hurricane Ida (1--2 September), so the standard errors for that category rest on few storms. ", sup$both_dates[4], 100 * sup$ida_henri_share[4]),
      "Not a difference-in-differences design: there is no event time or reference period. Standard errors in parentheses, two-way clustered by pickup zone and date. *** p$<$0.01, ** p$<$0.05, * p$<$0.1.\\par\\endgroup"))
  writeLines(body, tex); wrap_for_beamer(tex)
  print(res[res$side == "both", ], row.names = FALSE); cat("wrote", tex, csv, sep = "\n")
}
```
