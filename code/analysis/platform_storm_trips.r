# ============================================================
# Script: platform_storm_trips.r
# Purpose: Full-year 2021 test of how each platform's trip count, trip share, engaged
#          driver time and wait change in heavy rain (Uber vs Lyft). Asks whether lost
#          Lyft trips are absorbed by Uber (riders switching) or lost (Lyft supply falls).
#          Not a DiD: rain-state contrasts within zone x hour-of-week, net of date FE.
# Inputs: clean_data/platform_zone_hour_2021.parquet (code/build/build_platform_zone_hour_2021.py)
#         clean_data/weather_zone_hour.parquet, clean_data/rain6h_zone_hour_2021.parquet
# Outputs: output/reg/platform_storm_trips_2021.tex, output/reg/platform_storm_trips_2021_excl_ida.tex
#          output/sum/platform_storm_trips_2021_coefs.csv
#          output/sum/platform_storm_trips_2021_states.csv
#          output/sum/platform_storm_trips_2021_ida_night.csv
# Timezone: every datetime_hour is America/New_York (asserted). Hour-of-week and date
#          are built in America/New_York. The DST fall-back wall-clock hour
#          (2021-11-07 01:00) is absent from the build and dropped from the grid.
# Author: EK  Date: 2026-12-13
# ============================================================

suppressPackageStartupMessages({ library(arrow); library(dplyr); library(tidyr); library(fixest) })
source("code/analysis/fhv_reg.r")  # wrap_for_beamer()
TZ <- "America/New_York"
SIG <- c("***" = 0.01, "**" = 0.05, "*" = 0.10)

# ---- load and check schema ---------------------------------------------------
p <- read_parquet("clean_data/platform_zone_hour_2021.parquet")
str(p)
stopifnot(attr(p$datetime_hour, "tzone") == TZ, is.integer(p$pu_zone_id), is.character(p$platform))
p <- filter(p, platform %in% c("Uber", "Lyft"))

w <- open_dataset("clean_data/weather_zone_hour.parquet") |>
  filter(datetime_hour >= as.POSIXct("2021-01-01 00:00", tz = TZ), datetime_hour < as.POSIXct("2022-01-01 00:00", tz = TZ)) |>
  select(pu_zone_id, datetime_hour, precip_mm) |> collect()
r6 <- read_parquet("clean_data/rain6h_zone_hour_2021.parquet") |> rename(pu_zone_id = zone_id)
w$datetime_hour <- as.POSIXct(w$datetime_hour, tz = TZ); r6$datetime_hour <- as.POSIXct(r6$datetime_hour, tz = TZ)
stopifnot(!anyDuplicated(w[c("pu_zone_id", "datetime_hour")]), !anyDuplicated(r6[c("pu_zone_id", "datetime_hour")]))

# ---- balanced zone x hour grid (missing platform cell = 0 trips) -------------
wide <- p |> select(pu_zone_id, datetime_hour, platform, n_trips, sum_trip_time_s, n_wait, sum_wait_s) |>
  pivot_wider(names_from = platform, values_from = c(n_trips, sum_trip_time_s, n_wait, sum_wait_s), values_fill = 0)
zones <- sort(unique(p$pu_zone_id))
hrs <- seq(as.POSIXct("2021-01-01 00:00", tz = TZ), as.POSIXct("2021-12-31 23:00", tz = TZ), by = "hour")
hrs <- hrs[format(hrs, "%Y-%m-%d %H", tz = TZ) != "2021-11-07 01"]  # ambiguous fall-back hour, dropped in build
g <- expand.grid(pu_zone_id = zones, datetime_hour = hrs) |>
  left_join(wide, by = c("pu_zone_id", "datetime_hour")) |>
  mutate(across(starts_with(c("n_trips_", "sum_trip_time_s_", "n_wait_", "sum_wait_s_")), ~ coalesce(.x, 0))) |>
  left_join(w, by = c("pu_zone_id", "datetime_hour")) |>
  left_join(r6, by = c("pu_zone_id", "datetime_hour"))
n_grid <- nrow(g); trips_grid <- sum(g$n_trips_Uber + g$n_trips_Lyft)
g <- filter(g, !is.na(precip_mm), !is.na(rain6h_mm))  # whole-city MRMS gap hours
cat(sprintf("Grid %s cells; %s after dropping weather-gap cells (%.2f%% of Uber+Lyft trips lost)\n",
            format(n_grid, big.mark = ","), format(nrow(g), big.mark = ","),
            100 * (1 - sum(g$n_trips_Uber + g$n_trips_Lyft) / trips_grid)))

g <- g |> mutate(
  state = case_when(precip_mm >= 25 & rain6h_mm >= 50 ~ "both_heavy", precip_mm >= 25 ~ "cur_heavy",
                    rain6h_mm >= 50 ~ "r6_heavy", precip_mm < 0.1 & rain6h_mm < 0.1 ~ "dry", TRUE ~ "other"),
  state = relevel(factor(state), "dry"),
  date = as.Date(datetime_hour, tz = TZ),                                   # local date
  how = paste(format(datetime_hour, "%u", tz = TZ), format(datetime_hour, "%H", tz = TZ)),  # local hour-of-week
  ida = date %in% as.Date(c("2021-09-01", "2021-09-02")),
  uber = n_trips_Uber, lyft = n_trips_Lyft, total = uber + lyft,
  uber_busy_min = sum_trip_time_s_Uber / 60, lyft_busy_min = sum_trip_time_s_Lyft / 60,
  lyft_share = ifelse(total > 0, lyft / total, NA_real_),
  wait_uber = ifelse(n_wait_Uber > 0, sum_wait_s_Uber / n_wait_Uber / 60, NA_real_),
  wait_lyft = ifelse(n_wait_Lyft > 0, sum_wait_s_Lyft / n_wait_Lyft / 60, NA_real_))

# ---- descriptives by state ----------------------------------------------------
states_df <- g |> group_by(state) |> summarise(
  cells = n(), dates = n_distinct(date), uber_trips = sum(uber), lyft_trips = sum(lyft),
  lyft_share = lyft_trips / (uber_trips + lyft_trips),
  uber_trips_per_cell = mean(uber), lyft_trips_per_cell = mean(lyft),
  wait_uber_min = sum(sum_wait_s_Uber) / sum(n_wait_Uber) / 60, wait_lyft_min = sum(sum_wait_s_Lyft) / sum(n_wait_Lyft) / 60,
  .groups = "drop")
print(as.data.frame(states_df), digits = 4)
write.csv(states_df, "output/sum/platform_storm_trips_2021_states.csv", row.names = FALSE)
heavy_dates <- g |> filter(state %in% c("cur_heavy", "r6_heavy", "both_heavy")) |> distinct(date) |> arrange(date)
cat("Heavy-rain dates:", format(heavy_dates$date), "\n")

# ---- regressions --------------------------------------------------------------
# PPML for counts and minutes (zeros kept); OLS for share (weights = trips) and log wait ratio.
fe <- "pu_zone_id^how + date"
fml_counts <- as.formula(paste("c(uber, lyft, total, uber_busy_min, lyft_busy_min) ~ state |", fe))
fml_share  <- as.formula(paste("lyft_share ~ state |", fe))
fml_wait   <- as.formula(paste("log(wait_lyft / wait_uber) ~ state |", fe))
run_all <- function(d, tag) {
  dw <- filter(d, n_wait_Uber >= 3, n_wait_Lyft >= 3, wait_uber > 0, wait_lyft > 0)
  m_c <- fepois(fml_counts, d, cluster = ~ pu_zone_id + date)
  m_s <- feols(fml_share, filter(d, total > 0), weights = ~ total, cluster = ~ pu_zone_id + date)
  m_w <- feols(fml_wait, dw, weights = ~ total, cluster = ~ pu_zone_id + date)
  ms <- c(as.list(m_c), list(m_s, m_w))
  names(ms) <- paste(tag, c("Uber trips", "Lyft trips", "Total trips", "Uber engaged min", "Lyft engaged min", "Lyft share", "Log Lyft/Uber wait"))
  ms
}
est_all  <- run_all(g, "All")
est_noid <- run_all(filter(g, !ida), "Excl. Ida")

coef_df <- bind_rows(lapply(names(c(est_all, est_noid)), function(nm) {
  m <- c(est_all, est_noid)[[nm]]; cf <- coef(m); s <- se(m); k <- grepl("heavy", names(cf))
  tibble(model = nm, term = sub("^state", "", names(cf)[k]), estimate = cf[k], se = s[k],
         p = pvalue(m)[k], pct = if (grepl("trips|min$", nm)) 100 * (exp(cf[k]) - 1) else NA_real_, nobs = nobs(m))
}))
write.csv(coef_df, "output/sum/platform_storm_trips_2021_coefs.csv", row.names = FALSE)
print(as.data.frame(coef_df), digits = 3)

# magnitude spot-check: no heavy-state count effect beyond +/-300% (exp(b) in (0.25, 4))
stopifnot(all(abs(coef_df$estimate[grepl("trips|min$", coef_df$model)]) < log(4)))

# ---- Ida night, citywide descriptive -----------------------------------------
win <- function(a, b) g$datetime_hour >= as.POSIXct(a, tz = TZ) & g$datetime_hour < as.POSIXct(b, tz = TZ)
ida_df <- bind_rows(
  g[win("2021-09-01 21:00", "2021-09-02 02:00"), ] |> mutate(window = "Ida 21:00-02:00"),
  g[win("2021-08-25 21:00", "2021-08-26 02:00"), ] |> mutate(window = "Week before, same hours")) |>
  group_by(window) |> summarise(uber = sum(uber), lyft = sum(lyft), total = uber + lyft, lyft_share = lyft / total,
                                wait_uber_min = sum(sum_wait_s_Uber) / sum(n_wait_Uber) / 60,
                                wait_lyft_min = sum(sum_wait_s_Lyft) / sum(n_wait_Lyft) / 60)
print(ida_df)
write.csv(ida_df, "output/sum/platform_storm_trips_2021_ida_night.csv", row.names = FALSE)

# ---- table --------------------------------------------------------------------
dict <- c("state::cur_heavy" = "Current hour $\\geq$ 25 mm", "state::r6_heavy" = "Previous 6 h $\\geq$ 50 mm",
          "state::both_heavy" = "Both", "statecur_heavy" = "Current hour $\\geq$ 25 mm",
          "stater6_heavy" = "Previous 6 h $\\geq$ 50 mm", "stateboth_heavy" = "Both",
          pu_zone_id = "Pickup zone", how = "Hour-of-week", date = "Date")
cnt <- states_df |> filter(state != "dry", state != "other")
notes_txt <- paste0(
  "Not a difference-in-differences: rain-state contrasts within pickup zone x hour-of-week, net of date fixed effects, so no event-study reference period applies. ",
  "Unit: pickup zone x hour, 2021, balanced (a zone-hour with no trips on a platform is a zero). Columns 1-5: Poisson pseudo-ML; coefficient b means a 100 x (exp(b) - 1) percent change vs dry. ",
  "Engaged minutes = sum of trip time of trips starting in the zone-hour (time with a passenger; idle time is not observed). ",
  "Column 6: Lyft share of Uber + Lyft trips, OLS weighted by trips. Column 7: log of Lyft over Uber mean wait (pickup minus request, trips with wait 0-2 h), cells with at least 3 valid waits on each platform, weighted by trips. ",
  "States (mutually exclusive, reference = dry, both below 0.1 mm): both = current hour at least 25 mm and previous 6 h at least 50 mm; current hour at least 25 mm; previous 6 h at least 50 mm; other wet hours are a separate category (not shown). ",
  sprintf("Cells (dates): current hour %s (%s), previous 6 h %s (%s), both %s (%s). ",
          cnt$cells[cnt$state == "cur_heavy"], cnt$dates[cnt$state == "cur_heavy"], cnt$cells[cnt$state == "r6_heavy"],
          cnt$dates[cnt$state == "r6_heavy"], cnt$cells[cnt$state == "both_heavy"], cnt$dates[cnt$state == "both_heavy"]),
  "Whole-city MRMS gap hours (no radar rain) are excluded. Completed trips only: unmet requests are not observed. ",
  "Standard errors two-way clustered by pickup taxi zone and date. Significance: *** p<0.01, ** p<0.05, * p<0.1.")
outc <- c("Uber trips", "Lyft trips", "Total trips", "Uber eng. min", "Lyft eng. min", "Lyft share", "Log Lyft/Uber wait")
for (spec in list(list(est = est_all, path = "output/reg/platform_storm_trips_2021.tex", smp = "All 2021"),
                  list(est = est_noid, path = "output/reg/platform_storm_trips_2021_excl_ida.tex", smp = "2021 excl. 1-2 Sep (Ida)"))) {
  hdr <- list("Design:" = rep("Within-city rain-state contrast", 7), "Sample:" = rep(spec$smp, 7), "Outcome:" = outc)
  etable(unname(spec$est), dict = dict, keep = "%heavy", fitstat = ~ n, tex = TRUE, file = spec$path, replace = TRUE,
         signif.code = SIG, headers = hdr, notes = notes_txt)
  wrap_for_beamer(spec$path)
  cat("Wrote", spec$path, "\n")
}
