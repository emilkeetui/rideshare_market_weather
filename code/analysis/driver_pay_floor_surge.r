# ============================================================
# Script: driver_pay_floor_surge.r
# Purpose: Test how driver pay is set in heavy rain. Test A: does driver_pay sit at the TLC
#          per-trip floor more often in heavy-rain states? Test B: is the storm premium in pay
#          (and fare) over its dry-hour prediction a constant dollar amount (additive) or
#          proportional to normal pay/fare (multiplicative)? Neither mechanism is presumed.
#          Uber and Lyft are estimated; Via is descriptive only.
# Inputs: clean_data/pay_floor_cells_2021.parquet (built by code/build/build_pay_floor_cells.py)
#         output/sum/pay_floor_ratio_hist_2021.csv, output/sum/pay_floor_hourly_2021.csv
#         clean_data/ida_event_windows.json
# Outputs: output/sum/pay_floor_descriptives_2021.tex, output/sum/pay_floor_wald_2021.csv
#          output/reg/driver_pay_floor_surge_2021.tex (+ .rds)
#          output/fig/pay_floor_ratio_hist_2021.png, pay_premium_by_trip_size_2021.png,
#          pay_floor_ida_hourly_2021.png
# Timezone: cells carry only a pickup Date (local America/New_York wall clock); month and
#          day-of-week come from it. Hourly CSV datetime_hour is ISO with offset and is parsed
#          with tz = "America/New_York"; the Ida window comes from the JSON, not hardcoded.
# Author: EK  Date: 2026-12-03
# ============================================================

suppressPackageStartupMessages({
  library(arrow); library(dplyr); library(tidyr); library(fixest); library(ggplot2); library(jsonlite)
})
source("code/analysis/fhv_reg.r")  # wrap_for_beamer()

STATES <- c("dry", "other", "cur_heavy", "r6_heavy", "both_heavy")
HEAVY  <- c("cur_heavy", "r6_heavy", "both_heavy")
parse_iso_ny <- function(x) {  # ISO8601 with colon offset -> POSIXct, America/New_York display
  as.POSIXct(sub("([+-][0-9]{2}):([0-9]{2})$", "\\1\\2", x), format = "%Y-%m-%dT%H:%M:%S%z", tz = "America/New_York")
}

# ---- 4.1 load ------------------------------------------------------------
cells <- arrow::read_parquet("clean_data/pay_floor_cells_2021.parquet")
str(cells)
stopifnot(is.integer(cells$pu_zone_id), inherits(cells$date, "Date"), is.character(cells$platform),
          !anyNA(cells$platform), !anyNA(cells$pu_zone_id), !anyNA(cells$date), !anyNA(cells$state))

cells <- cells |>
  mutate(month = as.integer(format(date, "%m")), dow = as.integer(format(date, "%u")), date_int = as.integer(date),
         state = factor(state, levels = STATES),
         resid_pay = sum_resid_pay / n_trips, resid_fare = sum_resid_fare / n_trips,
         pay_hat = sum_pay_hat / n_trips, fare_hat = sum_fare_hat / n_trips,
         share_at_floor = ifelse(n_eligible > 0, n_at_floor / n_eligible, NA_real_),
         log_pay_floor = ifelse(n_eligible > 0, sum_log_pay_floor / n_eligible, NA_real_))
months_used <- sort(unique(cells$month))
dir.create("output/sum", showWarnings = FALSE, recursive = TRUE)
dir.create("output/reg", showWarnings = FALSE, recursive = TRUE)
dir.create("output/fig", showWarnings = FALSE, recursive = TRUE)

# ---- 4.2 Table 1: descriptives ---------------------------------------------
desc_row <- function(d, label) {
  tibble(label = label, trips = sum(d$n_trips), dates = n_distinct(d$date),
         driver_share = sum(d$sum_driver_share) / sum(d$n_trips),
         gm_ratio = exp(sum(d$sum_log_pay_floor) / sum(d$n_eligible)),
         at_floor = sum(d$n_at_floor) / sum(d$n_eligible), below_floor = sum(d$n_below_floor) / sum(d$n_eligible),
         resid_pay = sum(d$sum_resid_pay) / sum(d$n_trips), resid_fare = sum(d$sum_resid_fare) / sum(d$n_trips))
}
desc <- bind_rows(lapply(sort(unique(cells$platform)), function(p) {
  dp <- filter(cells, platform == p)
  bind_rows(lapply(STATES, function(s) if (any(dp$state == s)) desc_row(filter(dp, state == s), paste(p, s)) else NULL),
            if (any(dp$ida_during)) desc_row(filter(dp, ida_during), paste(p, "ida_during (any state)")) else NULL)
}))
fmt <- function(x, d = 3) formatC(x, format = "f", digits = d, big.mark = ",")
tex_lines <- c("\\begin{tabular}{lrrrrrrrr}", "\\toprule",
  "Platform, state & Trips & Dates & Driver share & Pay/floor (geo.) & At floor & Below floor & Resid. pay (\\$) & Resid. fare (\\$) \\\\", "\\midrule",
  apply(desc, 1, function(r) paste0(gsub("_", "\\\\_", r[["label"]]), " & ", fmt(as.numeric(r[["trips"]]), 0), " & ", r[["dates"]], " & ",
        fmt(as.numeric(r[["driver_share"]])), " & ", fmt(as.numeric(r[["gm_ratio"]])), " & ", fmt(as.numeric(r[["at_floor"]])), " & ",
        fmt(as.numeric(r[["below_floor"]])), " & ", fmt(as.numeric(r[["resid_pay"]]), 2), " & ", fmt(as.numeric(r[["resid_fare"]]), 2), " \\\\")),
  "\\bottomrule", "\\end{tabular}",
  paste0("\\\\[2pt]\\parbox{\\linewidth}{\\footnotesize Notes: descriptive, not causal. Months: ", paste(months_used, collapse = ","),
         " of 2021. Pay/floor is the geometric mean of driver pay over the TLC per-trip floor; at/below floor shares are over floor-eligible trips ",
         "(in-city, not shared, not wheelchair-accessible; the floor uses \\$1.1038 per mile and \\$0.5021 per minute, derived for 2021). ",
         "Resid. = trip minus its dry-hour prediction by platform. States are mutually exclusive: both\\_heavy = current hour at least 25 mm and previous 6 h at least 50 mm; ",
         "cur\\_heavy = current hour at least 25 mm; r6\\_heavy = previous 6 h at least 50 mm; dry = both below 0.1 mm; other = the rest. ",
         "Via is descriptive only.}"))
desc_path <- "output/sum/pay_floor_descriptives_2021.tex"
writeLines(tex_lines, desc_path)
wrap_for_beamer(desc_path)
print(as.data.frame(desc), digits = 4)

# ---- 4.3-4.4 estimation (Uber, Lyft) ----------------------------------------
cl <- ~ pu_zone_id + date_int
fe <- "| pu_zone_id + month + dow"
fml_floor     <- share_at_floor ~ i(state, ref = "dry") | pu_zone_id + month + dow
fml_logfloor  <- log_pay_floor  ~ i(state, ref = "dry") | pu_zone_id + month + dow
fml_pay       <- resid_pay  ~ pay_hat  + i(state, ref = "dry") + i(state, pay_hat,  ref = "dry") | pu_zone_id + month + dow
fml_fare      <- resid_fare ~ fare_hat + i(state, ref = "dry") + i(state, fare_hat, ref = "dry") | pu_zone_id + month + dow

est <- list(); n_cells <- list(); n_trips <- list()
for (p in c("Uber", "Lyft")) {
  d <- filter(cells, platform == p)
  de <- filter(d, n_eligible > 0)
  est[[paste(p, "pay")]]   <- feols(fml_pay,  data = d, weights = ~n_trips, cluster = cl, lean = TRUE)
  est[[paste(p, "fare")]]  <- feols(fml_fare, data = d, weights = ~n_trips, cluster = cl, lean = TRUE)
  n_cells[[p]] <- nrow(d); n_trips[[p]] <- sum(d$n_trips)
  est[[paste(p, "floor")]]    <- feols(fml_floor,    data = de, weights = ~n_eligible, cluster = cl, lean = TRUE)
  est[[paste(p, "logfloor")]] <- feols(fml_logfloor, data = de, weights = ~n_eligible, cluster = cl, lean = TRUE)
}
est <- est[c("Uber pay", "Uber fare", "Lyft pay", "Lyft fare", "Uber floor", "Lyft floor", "Uber logfloor", "Lyft logfloor")]

# Wald tests per heavy state: H0 delta_s = 0 (purely additive) and H0 gamma_s = 0 (purely multiplicative)
wald_rows <- list()
for (nm in c("Uber pay", "Uber fare", "Lyft pay", "Lyft fare")) {
  m <- est[[nm]]; cn <- names(coef(m))
  for (s in HEAVY) {
    lvl <- cn[grepl(paste0("^state::", s, "$"), cn)]; slp <- cn[grepl(paste0("^state::", s, ":"), cn)]
    if (length(lvl) == 0 || length(slp) == 0) next  # state absent for this platform (collinear / no cells)
    w_d <- wald(m, keep = paste0("^", gsub("([:])", "\\\\\\1", slp), "$"), print = FALSE)
    w_g <- wald(m, keep = paste0("^", gsub("([:])", "\\\\\\1", lvl), "$"), print = FALSE)
    wald_rows[[length(wald_rows) + 1]] <- tibble(model = nm, state = s,
      gamma = unname(coef(m)[lvl]), gamma_se = unname(se(m)[lvl]), delta = unname(coef(m)[slp]), delta_se = unname(se(m)[slp]),
      p_delta_eq_0 = w_d$p, p_gamma_eq_0 = w_g$p)
  }
}
wald_df <- bind_rows(wald_rows)
write.csv(wald_df, "output/sum/pay_floor_wald_2021.csv", row.names = FALSE)
print(as.data.frame(wald_df), digits = 4)

dict <- c(pay_hat = "Normal pay (dry-hour prediction, \\$)", fare_hat = "Normal fare (dry-hour prediction, \\$)",
          state = "State", resid_pay = "Pay - predicted pay", resid_fare = "Fare - predicted fare",
          share_at_floor = "Share at floor", log_pay_floor = "Log(pay / floor)",
          pu_zone_id = "Pickup zone", month = "Month", dow = "Day-of-week")
n_tr <- sapply(c("Uber", "Lyft"), function(p) n_trips[[p]]); n_ce <- sapply(c("Uber", "Lyft"), function(p) n_cells[[p]])
notes_txt <- paste0(
  "Not a difference-in-differences: comparisons are across rain states within the same pickup zone, month and day-of-week, so no event-study reference period applies. ",
  "Columns 1-4: dependent variable is trip minus its dry-hour prediction (dollars), cell mean; the state main effect is the additive dollar premium (gamma) and the state x normal-pay interaction is the premium per dollar of normal pay (delta). Normal pay or fare is not centered. ",
  "Columns 5-8: share of floor-eligible trips at the TLC floor (within 1 percent or 5 cents of it), and mean log of pay over floor. ",
  "TLC floor per trip = 1.1038 x miles + 0.5021 x minutes (Rule 59B-24: (0.631 miles + 0.287 minutes) / 0.58, raised 1.46 percent in Feb 2020; derived for 2021, not read from a TLC notice). ",
  "Floor-eligible trips are in-city (pickup not EWR; dropoff not EWR, unknown or outside NYC), not matched as shared and not wheelchair-accessible. ",
  "States (mutually exclusive, reference = dry): both_heavy = current-hour rain at least 25 mm and previous 6 h rain at least 50 mm; cur_heavy = current hour at least 25 mm; r6_heavy = previous 6 h at least 50 mm; dry = both below 0.1 mm; other = the rest. ",
  "Normal pay and fare are fitted by platform on dry, floor-eligible hours (2 percent sample, excluding Tropical Storm Henri dates and the Ida window) and applied out of sample; the normal-pay regressor is the cell mean within a ventile bin of predicted pay (a grouping estimator). ",
  "Standard errors two-way clustered by pickup taxi zone and pickup date. Fixed effects: pickup zone, month, day-of-week. Weights: trips (columns 1-4) or floor-eligible trips (5-8). ",
  "Access-a-Ride excluded. Trips in 45 whole-city MRMS gap hours (no radar rain), none in the Ida window, are excluded (July 3.4 percent, August 0, September 2.2 percent of trips). Significance: *** p<0.01, ** p<0.05, * p<0.1. ",
  sprintf("N cells: Uber %s, Lyft %s; N trips: Uber %s, Lyft %s; months = %s of 2021.", format(n_ce[["Uber"]], big.mark = ","), format(n_ce[["Lyft"]], big.mark = ","),
          format(n_tr[["Uber"]], big.mark = ","), format(n_tr[["Lyft"]], big.mark = ","), paste(months_used, collapse = ",")))
tex_path <- "output/reg/driver_pay_floor_surge_2021.tex"
etable(est, dict = dict, fitstat = ~ n + r2, tex = TRUE, file = tex_path, replace = TRUE,
       signif.code = c("***" = 0.01, "**" = 0.05, "*" = 0.10),
       headers = list("Design:" = rep("Rain-state contrast", 8),
                      "Outcome:" = c("Pay premium", "Fare premium", "Pay premium", "Fare premium", "Share at floor", "Share at floor", "Log pay/floor", "Log pay/floor"),
                      "Platform:" = c("Uber", "Uber", "Lyft", "Lyft", "Uber", "Lyft", "Uber", "Lyft")),
       notes = notes_txt)
wrap_for_beamer(tex_path)
saveRDS(est, "output/reg/driver_pay_floor_surge_2021.rds")
print(etable(est, dict = dict, fitstat = ~ n + r2, signif.code = c("***" = 0.01, "**" = 0.05, "*" = 0.10)))

# ---- 4.5 figures -------------------------------------------------------------
plat_levels <- c("Uber", "Lyft")
grp_levels <- c("dry", "cur_heavy", "r6_heavy", "ida_during")

# Fig 1: pay / floor ratio density
hist <- read.csv("output/sum/pay_floor_ratio_hist_2021.csv", stringsAsFactors = FALSE) |>
  filter(platform %in% plat_levels, ratio_bin_lo >= 0.5, ratio_bin_lo < 3)
h_long <- bind_rows(lapply(c("dry", "cur_heavy", "r6_heavy"), function(s) filter(hist, state == s) |> mutate(group = s)),
                    filter(hist, ida_during == TRUE | ida_during == "True") |> mutate(group = "ida_during")) |>
  group_by(platform, group, ratio_bin_lo) |> summarise(n_trips = sum(n_trips), .groups = "drop")
h_tot <- read.csv("output/sum/pay_floor_ratio_hist_2021.csv", stringsAsFactors = FALSE) |> filter(platform %in% plat_levels)
tot <- bind_rows(lapply(c("dry", "cur_heavy", "r6_heavy"), function(s) filter(h_tot, state == s) |> mutate(group = s)),
                 filter(h_tot, ida_during == TRUE | ida_during == "True") |> mutate(group = "ida_during")) |>
  group_by(platform, group) |> summarise(total = sum(n_trips), .groups = "drop")  # includes tails so density is over all eligible trips
h_long <- left_join(h_long, tot, by = c("platform", "group")) |>
  mutate(density = n_trips / total / 0.01, group = factor(group, levels = grp_levels), platform = factor(platform, levels = plat_levels)) |>
  filter(ratio_bin_lo >= 0.8, ratio_bin_lo <= 2.5)
p1 <- ggplot(h_long, aes(ratio_bin_lo, density, colour = group)) + geom_line() + geom_vline(xintercept = 1, linetype = "dashed") +
  facet_wrap(~platform) + labs(x = "Driver pay / TLC floor", y = "Density (share of eligible trips per unit)", colour = NULL) + theme_classic()
ggsave("output/fig/pay_floor_ratio_hist_2021.png", p1, width = 9, height = 4, dpi = 300)

# Fig 2: binned scatter of premium against normal pay / fare (key picture)
bs <- bind_rows(lapply(c("dry", "cur_heavy", "r6_heavy"), function(s) filter(cells, state == s) |> mutate(group = s)),
                filter(cells, ida_during) |> mutate(group = "ida_during")) |>
  filter(platform %in% plat_levels) |>
  group_by(platform, group, hat_bin) |>
  summarise(n = sum(n_trips), pay_hat = sum(sum_pay_hat) / n, resid_pay = sum(sum_resid_pay) / n,
            fare_hat = sum(sum_fare_hat) / n, resid_fare = sum(sum_resid_fare) / n, .groups = "drop")
bs_long <- bind_rows(bs |> transmute(platform, group, hat_bin, outcome = "Pay", x = pay_hat, y = resid_pay),
                     bs |> transmute(platform, group, hat_bin, outcome = "Fare", x = fare_hat, y = resid_fare)) |>
  mutate(group = factor(group, levels = grp_levels), platform = factor(platform, levels = plat_levels), outcome = factor(outcome, levels = c("Pay", "Fare")))
p2 <- ggplot(bs_long, aes(x, y, colour = group)) + geom_hline(yintercept = 0, colour = "grey70") + geom_line() + geom_point(size = 1) +
  facet_grid(outcome ~ platform, scales = "free") +
  labs(x = "Normal pay or fare for the trip (dry-hour prediction, $); mean by ventile of predicted pay", y = "Premium over normal ($)", colour = NULL) + theme_classic()
ggsave("output/fig/pay_premium_by_trip_size_2021.png", p2, width = 9, height = 6.5, dpi = 300)

# Fig 3: hourly series around Ida, shading the 'during' window from the JSON
hr <- read.csv("output/sum/pay_floor_hourly_2021.csv", stringsAsFactors = FALSE) |>
  filter(platform %in% plat_levels) |> mutate(hour = parse_iso_ny(datetime_hour))
stopifnot(!anyNA(hr$hour))
win <- fromJSON("clean_data/ida_event_windows.json")$windows$during
w_lo <- parse_iso_ny(win$start); w_hi <- parse_iso_ny(win$end)  # America/New_York
hr_long <- hr |> select(platform, hour, share_at_floor, mean_resid_pay, mean_resid_fare) |>
  pivot_longer(c(share_at_floor, mean_resid_pay, mean_resid_fare), names_to = "metric", values_to = "value") |>
  mutate(metric = factor(metric, levels = c("share_at_floor", "mean_resid_pay", "mean_resid_fare"),
                         labels = c("Share at floor", "Mean pay premium ($)", "Mean fare premium ($)")),
         platform = factor(platform, levels = plat_levels))
p3 <- ggplot(hr_long, aes(hour, value, colour = platform)) +
  annotate("rect", xmin = w_lo, xmax = w_hi, ymin = -Inf, ymax = Inf, alpha = 0.15) +
  geom_line() + facet_grid(metric ~ ., scales = "free_y") + labs(x = "Pickup hour (America/New_York)", y = NULL, colour = NULL) + theme_classic()
ggsave("output/fig/pay_floor_ida_hourly_2021.png", p3, width = 9, height = 7, dpi = 300)

# ---- 4.6 spot check (magnitudes, never signs) --------------------------------
cat("\n=== Spot check ===\n")
for (nm in c("Uber pay", "Uber fare", "Lyft pay", "Lyft fare")) {
  cf <- coef(est[[nm]]); cn <- names(cf)
  g <- cf[grepl("^state::[a-z_0-9]+$", cn) & grepl("heavy", cn)]; dl <- cf[grepl(":(pay|fare)_hat", cn) & grepl("heavy", cn)]
  cat(sprintf("%-10s gamma ($): %s | delta: %s\n", nm, paste(names(g), round(g, 2), collapse = "; "), paste(names(dl), round(dl, 3), collapse = "; ")))
  if (any(abs(g) > 30)) cat("  FLAG: |gamma| > $30\n")
  if (any(abs(dl) > 2)) cat("  FLAG: |delta| > 2\n")
}
cat("Done.\n")
