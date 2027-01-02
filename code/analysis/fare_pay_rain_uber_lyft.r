# ============================================================
# Script: fare_pay_rain_uber_lyft.r
# Purpose: How rain changes (1) the fare - driver pay gap and (2) driver pay / fare, with every term
#          interacted with an Uber dummy (Lyft is the reference). docs/riders_on_the_storm.tex, eq. gap and share.
# Inputs:  clean_data/od_weather_cells_2021_v3/cells_2021-MM.parquet (platform x PU zone x DO zone x pickup hour x
#          dropoff hour; origin rain at the pickup hour, destination rain at the dropoff hour)
# Outputs: output/reg/fare_pay_rain_2021/<spec>_<weight>.rds (one per run)
#          output/reg/fare_pay_rain_2021.tex, output/reg/fare_pay_rain_robust_2021.tex
#          output/reg/fare_pay_rain_bins_2021.tex, output/sum/fare_pay_rain_bins_coefs_2021.csv (mode bins_table)
#          output/sum/fare_pay_rain_coefs_2021.csv, output/fig/fare_pay_rain_2021.png
# Usage:   Rscript --vanilla fare_pay_rain_uber_lyft.r fit <spec> <trip|dollar> [months=01,..,12] [out=output] [zones=all]
#          Rscript --vanilla fare_pay_rain_uber_lyft.r tables [out=output]
#          Rscript --vanilla fare_pay_rain_uber_lyft.r fit bins <trip|dollar>, then bins_table [out=output]   (5 rain categories)
#          Add force=1 to overwrite. Specs: main month_fe no_time no_airport
# Weights: trip = trips (outcomes gap, fare, driver_pay, driver_share as a mean of trip ratios);
#          dollar = fare dollars (driver_share_dollar = pay dollars / fare dollars; headline share, because the trip
#          ratio reaches 3,166 in Sep 2021 on near-zero fares).
# Estimator: exact WLS on cell means from accumulated cross-products, one month in memory at a time. Miles and minutes
#          vary within a cell, so this is a grouping estimator, not trip-level OLS (about 1.6 trips per cell).
# Timezone: date, dow and pu_hod are pickup America/New_York local time, set in build_od_weather_cells.py. No conversion here.
# Author: EK  Date: 2026-12-30
# ============================================================
suppressPackageStartupMessages({library(arrow); library(dplyr); library(Matrix); library(ggplot2)})
source("code/analysis/fhv_reg.r")                      # wrap_for_beamer()

args <- commandArgs(trailingOnly = TRUE)
opt <- function(k, default) { h <- grep(paste0("^", k, "="), args, value = TRUE); if (length(h)) sub("^[^=]+=", "", h[1]) else default }
mode <- args[1]; out <- opt("out", "output"); force <- opt("force", "0") == "1"
months <- strsplit(opt("months", paste(sprintf("%02d", 1:12), collapse = ",")), ",")[[1]]
zones <- if (opt("zones", "all") == "all") 1:263 else as.integer(strsplit(opt("zones", "all"), ",")[[1]])
rds_dir <- file.path(out, "reg", "fare_pay_rain_2021")
specs <- c(main = "Main", month_fe = "Month FE", no_time = "No minutes", no_airport = "No airports")
bin_specs <- c(bins = "Rain categories")               # fitted separately; reported by mode bins_table, not by mode tables
RAIN_CUTS <- c(0.1, 2.5, 7.6, 25)                      # mm/h lower bounds of rain categories 1-4; below 0.1 = no rain (omitted)
BIN_LABS <- c("Light (0.1--2.5 mm)", "Moderate (2.5--7.6 mm)", "Heavy (7.6--25 mm)", "Extreme (25 mm or more)")
WET_MM <- 0.1                                          # rain dummy cut; same dry cut as build_pay_floor_cells.py
AIRPORTS <- c(1L, 132L, 138L)                          # EWR, JFK, LGA
guard <- function(p) if (any(file.exists(p)) && !force) stop("exists, rerun with force=1 only after the user agrees: ", paste(p[file.exists(p)], collapse = ", "))

load_cells <- function(m, spec, weight) {
  d <- open_dataset(sprintf("clean_data/od_weather_cells_2021_v3/cells_2021-%s.parquet", m)) |>
    filter(platform %in% c("Uber", "Lyft"), do_zone_id != 265L,   # Via ended in 2021; 265 = outside NYC, no weather
           !is.na(pu_precip_mm), !is.na(do_precip_mm), pu_zone_id %in% zones) |>
    select(platform, pu_zone_id, do_zone_id, date, dow, pu_hod, n_trips, sum_driver_share, sum_fare, sum_driver_pay,
           sum_trip_miles, sum_trip_time, pu_precip_mm, do_precip_mm) |> collect()
  if (spec == "no_airport") d <- d[!(d$pu_zone_id %in% AIRPORTS | d$do_zone_id %in% AIRPORTS), ]
  n <- as.numeric(d$n_trips); u <- as.integer(d$platform == "Uber"); fare <- d$sum_fare / n; pay <- d$sum_driver_pay / n
  Y <- if (weight == "trip") cbind(gap = fare - pay, driver_share = d$sum_driver_share / n, fare = fare, driver_pay = pay)
       else cbind(driver_share_dollar = d$sum_driver_pay / d$sum_fare)
  r <- function(x) as.numeric(x >= WET_MM)
  X <- cbind(miles = d$sum_trip_miles / n, minutes = d$sum_trip_time / n / 60, rain_o = r(d$pu_precip_mm), rain_d = r(d$do_precip_mm))
  if (spec == "bins") {                                # one dummy per rain category and trip end; no rain is omitted
    b <- function(x, end) { k <- findInterval(x, RAIN_CUTS); z <- sapply(1:4, function(j) as.numeric(k == j)); colnames(z) <- paste0("rain_", end, 1:4); z }
    X <- cbind(X[, c("miles", "minutes")], b(d$pu_precip_mm, "o"), b(d$do_precip_mm, "d"))
  }
  if (spec == "no_time") X <- X[, colnames(X) != "minutes"]
  XU <- X * u; colnames(XU) <- paste0(colnames(X), ":uber")
  fe <- list(d$pu_zone_id, d$do_zone_id, (d$dow - 1L) * 24L + d$pu_hod + 1L)      # origin first; hour of week 1..168
  if (spec == "month_fe") fe[[4]] <- rep(as.integer(m), length(n))
  list(Y = Y, X = cbind(X, XU), w = if (weight == "trip") n else d$sum_fare, plat = u, fe = fe, pu = d$pu_zone_id, date = as.integer(d$date))
}

# stream_fe(): exact WLS of several outcomes on X plus platform-interacted FEs, one month in memory at a time.
# load_month(m) returns list(Y = matrix, X = matrix, w, plat (0 = Lyft, 1 = Uber), fe = list of integer codes >= 1,
#   pu (zone id), date (integer day)). fe_max = max code of each FE. FE 1 must be the pickup zone.
stream_fe <- function(months, load_month, fe_max, verbose = TRUE) {
  off <- c(0, cumsum(2 * fe_max))                      # each FE has a Lyft block then an Uber block
  P <- off[length(off)]
  make_D <- function(d) {
    n <- length(d$w)
    j <- unlist(lapply(seq_along(d$fe), function(q) off[q] + d$plat * fe_max[q] + d$fe[[q]]))
    Matrix::sparseMatrix(i = rep(seq_len(n), length(d$fe)), j = j, x = 1, dims = c(n, P))
  }
  DD <- 0; DX <- 0; DY <- 0; XX <- 0; XY <- 0; YY <- 0; N <- 0; W <- 0; SY <- 0
  for (m in months) {                                  # pass 1: cross-products
    t0 <- proc.time()[[3]]; d <- load_month(m); D <- make_D(d); sw <- sqrt(d$w)
    Ds <- D; Ds@x <- Ds@x * sw[Ds@i + 1L]; Xs <- d$X * sw; Ys <- d$Y * sw
    DD <- DD + as.matrix(Matrix::crossprod(Ds)); DX <- DX + as.matrix(Matrix::crossprod(Ds, Xs))
    DY <- DY + as.matrix(Matrix::crossprod(Ds, Ys)); XX <- XX + crossprod(Xs)
    XY <- XY + crossprod(Xs, Ys); YY <- YY + colSums(Ys^2); SY <- SY + colSums(d$Y * d$w)
    N <- N + length(d$w); W <- W + sum(d$w)
    if (verbose) cat("pass 1", m, format(length(d$w), big.mark = ","), "cells", round(proc.time()[[3]] - t0), "s\n")
    rm(d, D, Ds, Xs, Ys); gc(verbose = FALSE)
  }
  keep <- which(diag(DD) > 0)                          # drop empty levels, then one reference level per extra FE x platform
  for (q in seq_along(fe_max)[-1]) for (p in 0:1) {
    blk <- off[q] + p * fe_max[q] + seq_len(fe_max[q]); keep <- setdiff(keep, intersect(keep, blk)[1])
  }
  ch <- chol(DD[keep, keep])                           # errors if the FEs are collinear
  sol <- function(B) { out <- matrix(0, P, ncol(B)); out[keep, ] <- backsolve(ch, forwardsolve(t(ch), B[keep, , drop = FALSE])); out }
  Gx <- sol(DX); Gy <- sol(DY)
  bread <- solve(XX - crossprod(DX, Gx)); B <- bread %*% (XY - crossprod(DX, Gy))
  dimnames(B) <- list(colnames(XX), colnames(XY))
  k <- nrow(B); L <- ncol(B); S <- vector("list", L); ssr <- 0
  for (m in months) {                                  # pass 2: scores by pickup zone x date
    t0 <- proc.time()[[3]]; d <- load_month(m); D <- make_D(d)
    Xt <- d$X - as.matrix(D %*% Gx); E <- d$Y - as.matrix(D %*% Gy) - Xt %*% B
    ssr <- ssr + colSums(d$w * E^2); key <- d$date * 1000 + d$pu
    for (l in seq_len(L)) S[[l]] <- rbind(S[[l]], rowsum(Xt * (E[, l] * d$w), key))
    if (verbose) cat("pass 2", m, round(proc.time()[[3]] - t0), "s\n")
    rm(d, D, Xt, E); gc(verbose = FALSE)
  }
  key <- as.numeric(rownames(S[[1]])); stopifnot(!anyDuplicated(key))   # each date sits in one month
  dt <- key %/% 1000; pu <- key %% 1000; Gmin <- min(length(unique(dt)), length(unique(pu)))
  Kadj <- (N - 1) / (N - (k + length(keep) - sum(keep <= off[2]) + 1))  # pickup-zone FE is nested in the cluster
  V <- lapply(S, function(s) bread %*% (crossprod(rowsum(s, dt)) + crossprod(rowsum(s, pu)) - crossprod(s)) %*% bread *
                Gmin / (Gmin - 1) * Kadj)
  V <- lapply(V, function(v) {                          # same repair as fixest when two-way V is not PSD
    e <- eigen((v + t(v)) / 2, symmetric = TRUE)
    if (any(e$values < 0)) { warning("vcov not PSD; negative eigenvalues floored"); v <- e$vectors %*% (pmax(e$values, 1e-16) * t(e$vectors)) }
    v })
  V <- lapply(V, function(v) { dimnames(v) <- list(rownames(B), rownames(B)); v }); names(V) <- colnames(B)
  list(coef = B, vcov = V, n_cells = N, n_trips = W, df = Gmin - 1, n_dates = length(unique(dt)),
       n_zones = length(unique(pu)), r2 = 1 - ssr / (YY - SY^2 / W), ybar = SY / W)
}

# linear combination of coefficients: estimate and SE
lin <- function(f, y, a) { b <- f$coef[, y]; w <- setNames(numeric(length(b)), names(b)); w[names(a)] <- a
  e <- sum(w * b); s <- sqrt(drop(w %*% f$vcov[[y]] %*% w)); c(est = e, se = s, p = 2 * pt(-abs(e / s), f$df)) }
combos <- list(rain_o_lyft = c(rain_o = 1), rain_o_uber = c(rain_o = 1, "rain_o:uber" = 1), rain_o_diff = c("rain_o:uber" = 1),
               rain_d_lyft = c(rain_d = 1), rain_d_uber = c(rain_d = 1, "rain_d:uber" = 1), rain_d_diff = c("rain_d:uber" = 1),
               both_lyft = c(rain_o = 1, rain_d = 1), both_uber = c(rain_o = 1, rain_d = 1, "rain_o:uber" = 1, "rain_d:uber" = 1),
               both_diff = c("rain_o:uber" = 1, "rain_d:uber" = 1),
               miles_lyft = c(miles = 1), miles_diff = c("miles:uber" = 1), minutes_lyft = c(minutes = 1), minutes_diff = c("minutes:uber" = 1))

if (mode == "fit") {
  spec <- args[2]; weight <- args[3]; stopifnot(spec %in% c(names(specs), names(bin_specs)), weight %in% c("trip", "dollar"))
  dir.create(rds_dir, recursive = TRUE, showWarnings = FALSE)
  path <- file.path(rds_dir, sprintf("%s_%s.rds", spec, weight)); guard(path)
  f <- stream_fe(months, function(m) load_cells(m, spec, weight), if (spec == "month_fe") c(263L, 263L, 168L, 12L) else c(263L, 263L, 168L))
  if (weight == "trip") stopifnot(max(abs(f$coef[, "gap"] - f$coef[, "fare"] + f$coef[, "driver_pay"])) < 1e-6)   # gap = fare - pay exactly
  f$spec <- spec; f$weight <- weight; f$months <- months
  saveRDS(f, path); print(round(f$coef, 5)); cat("cells", f$n_cells, "dates", f$n_dates, "zones", f$n_zones, "saved", path, "\n")
}

if (mode == "tables") {
  tex <- file.path(out, "reg", c("fare_pay_rain_2021.tex", "fare_pay_rain_robust_2021.tex"))
  csv <- file.path(out, "sum", "fare_pay_rain_coefs_2021.csv"); png <- file.path(out, "fig", "fare_pay_rain_2021.png")
  guard(c(tex, csv, png)); for (d in c("reg", "sum", "fig")) dir.create(file.path(out, d), recursive = TRUE, showWarnings = FALSE)
  fits <- list(); for (s in names(specs)) for (w in c("trip", "dollar")) fits[[paste(s, w)]] <- readRDS(file.path(rds_dir, sprintf("%s_%s.rds", s, w)))
  res <- do.call(rbind, lapply(fits, function(f) do.call(rbind, lapply(colnames(f$coef), function(y) do.call(rbind, lapply(names(combos), function(k)
    if (all(names(combos[[k]]) %in% rownames(f$coef))) data.frame(spec = f$spec, outcome = y, term = k, t(lin(f, y, combos[[k]])), n_cells = f$n_cells)))))))
  rownames(res) <- NULL; res <- res[res$outcome != "driver_share", ]   # mean of trip ratios is not reported
  write.csv(res, csv, row.names = FALSE)
  cell <- function(s, y, k) { r <- res[res$spec == s & res$outcome == y & res$term == k, ]; if (!nrow(r)) return(c("--", ""))
    st <- if (r$p < .01) "***" else if (r$p < .05) "**" else if (r$p < .1) "*" else ""
    c(sprintf("%.4f$^{%s}$", r$est, st), sprintf("(%.4f)", r$se)) }
  rows <- function(lab, cs) c(paste0(lab, " & ", paste(vapply(cs, `[`, "", 1), collapse = " & "), " \\\\"),
                              paste0(" & ", paste(vapply(cs, `[`, "", 2), collapse = " & "), " \\\\"))
  num <- function(x) format(round(x), big.mark = ",", scientific = FALSE, trim = TRUE)
  mt <- fits[["main trip"]]; md <- fits[["main dollar"]]
  se_note <- "Standard errors in parentheses, two-way clustered by pickup zone and date. *** p$<$0.01, ** p$<$0.05, * p$<$0.1."
  sample_note <- sprintf("Uber and Lyft trips in 2021 within New York City, %s trips in %s cells (platform, origin, destination, pickup hour, dropoff hour). Trips to outside the city and trips in hours without radar rainfall are excluded.", num(mt$n_trips), num(mt$n_cells))
  ys <- c("gap", "driver_share_dollar", "fare", "driver_pay")
  blk <- function(k, lab) rows(lab, lapply(ys, function(y) cell("main", y, k)))
  body <- c("\\begingroup\\footnotesize\\setlength{\\tabcolsep}{2pt}", "\\begin{tabular}{lcccc}", "\\toprule", " & Fare $-$ pay (\\$) & Pay / fare & Fare (\\$) & Driver pay (\\$) \\\\", " & (1) & (2) & (3) & (4) \\\\", "\\midrule",
    "\\multicolumn{5}{l}{\\emph{Rain at both ends of the trip}} \\\\", blk("both_lyft", "Lyft"), blk("both_uber", "Uber"), blk("both_diff", "Uber $-$ Lyft"), "\\midrule",
    "\\multicolumn{5}{l}{\\emph{Coefficients}} \\\\", blk("rain_o_lyft", "Rain at origin"), blk("rain_d_lyft", "Rain at destination"), blk("miles_lyft", "Miles"), blk("minutes_lyft", "Minutes"),
    blk("rain_o_diff", "Uber $\\times$ rain at origin"), blk("rain_d_diff", "Uber $\\times$ rain at destination"), blk("miles_diff", "Uber $\\times$ miles"), blk("minutes_diff", "Uber $\\times$ minutes"), "\\midrule",
    "Origin, destination, hour-of-week FE $\\times$ platform & Yes & Yes & Yes & Yes \\\\",
    sprintf("Weight & Trips & Fare dollars & Trips & Trips \\\\"),
    sprintf("Mean of outcome & %.3f & %.3f & %.3f & %.3f \\\\", mt$ybar[["gap"]], md$ybar[["driver_share_dollar"]], mt$ybar[["fare"]], mt$ybar[["driver_pay"]]),
    paste0("Cells & ", paste(rep(num(mt$n_cells), 4), collapse = " & "), " \\\\"), "\\bottomrule", "\\end{tabular}", "",
    paste0("\\par\\footnotesize ", sample_note, " Rain is one if radar rainfall is at least 0.1 mm in the zone during the pickup hour (origin) or dropoff hour (destination). Lyft is the reference platform. Not a difference-in-differences design: there is no event time or reference period. ", se_note, "\\par\\endgroup"))
  writeLines(body, tex[1]); wrap_for_beamer(tex[1])
  sp <- names(specs); hdr <- function(t) sprintf("\\multicolumn{%d}{l}{\\emph{%s}} \\\\", length(sp) + 1, t)
  panel <- function(y, t) c(hdr(t), rows("Lyft", lapply(sp, cell, y = y, k = "both_lyft")), rows("Uber", lapply(sp, cell, y = y, k = "both_uber")), rows("Uber $-$ Lyft", lapply(sp, cell, y = y, k = "both_diff")))
  body <- c("\\begingroup\\footnotesize\\setlength{\\tabcolsep}{4pt}", sprintf("\\begin{tabular}{l%s}", strrep("c", length(sp))), "\\toprule", paste0(" & ", paste(specs, collapse = " & "), " \\\\"),
    paste0(" & ", paste(sprintf("(%d)", seq_along(sp)), collapse = " & "), " \\\\"), "\\midrule",
    panel("gap", "Fare $-$ pay (\\$), rain at both ends"), "\\midrule", panel("driver_share_dollar", "Pay / fare, weighted by fare dollars, rain at both ends"), "\\midrule",
    paste0("Cells & ", paste(vapply(sp, function(s) num(fits[[paste(s, "trip")]]$n_cells), ""), collapse = " & "), " \\\\"), "\\bottomrule", "\\end{tabular}", "",
    paste0("\\par\\footnotesize Each entry is the sum of the origin and destination rain effects. Rain is one if radar rainfall is at least 0.1 mm. Airports are JFK, LaGuardia and Newark, at either end. Uber and Lyft trips in 2021 within New York City. ", se_note, "\\par\\endgroup"))
  writeLines(body, tex[2]); wrap_for_beamer(tex[2])
  pd <- res[res$outcome %in% c("gap", "driver_share_dollar") & res$term %in% c("both_lyft", "both_uber"), ]
  pd$platform <- ifelse(pd$term == "both_uber", "Uber", "Lyft"); pd$spec <- factor(specs[pd$spec], levels = rev(specs))
  pd$outcome <- factor(pd$outcome, c("gap", "driver_share_dollar"), c("Fare - pay ($)", "Pay / fare"))
  tc <- qt(.975, mt$df)
  g <- ggplot(pd, aes(est, spec, colour = platform)) + geom_vline(xintercept = 0, linewidth = .3, colour = "grey50") +
    geom_pointrange(aes(xmin = est - tc * se, xmax = est + tc * se), position = position_dodge(width = .5), size = .3) + facet_wrap(~outcome, scales = "free_x") +
    scale_colour_manual(values = c(Lyft = "#C2185B", Uber = "#1F4E79")) + labs(x = "Effect of rain at both ends of the trip (95% CI)", y = NULL, colour = NULL) + theme_classic()
  ggsave(png, g, width = 8, height = 4, dpi = 300)
  print(res[res$spec == "main" & grepl("^both", res$term), c("outcome", "term", "est", "se", "p")], row.names = FALSE); cat("wrote", c(tex, csv, png), sep = "\n")
}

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
