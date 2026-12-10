# ============================================================
# Script: reddit_display_timeline.r
# Purpose: Tabulate hand-coded Reddit posts/screenshots on what NYC-area Uber and
#          Lyft drivers saw in the app; test the dated claims in
#          docs/reddit_display_claims.csv (PROVISIONAL rule-based labels only).
# Inputs: clean_data/reddit_display_codes.parquet
#         docs/reddit_display_claims.csv
# Outputs: output/sum/reddit_display_counts_quarterly.csv
#          output/fig/reddit_upfront_by_geo.png
#          output/fig/reddit_destination_lyft_nyc.png
#          output/fig/reddit_surge_display.png
#          output/sum/reddit_display_claim_evidence.csv
#          output/sum/reddit_display_recode_agreement.csv
#          output/sum/reddit_display_opus_review.csv
# Notes:  created_local is America/New_York (written by build_reddit_display_codes.py).
#         Reddit is a self-selected sample: counts date and confirm features;
#         they do not measure prevalence. Main coder only, except the recode file.
#         Rows kept: relevant, confidence high/med, feature and status non-missing.
#         Pre-acceptance features (what a driver sees BEFORE accepting) are
#         restricted to screen in (request_card, unknown) or feature == trip_radar,
#         and trip_type != delivery. Other features (rate card, surge, receipt fare,
#         bonus) are not screen-restricted; deliveries are dropped everywhere.
# Author: EK  Date: 2026-12-06
# ============================================================

suppressPackageStartupMessages({
  library(arrow); library(dplyr); library(tidyr); library(ggplot2); library(readr)
})

dir.create("output/sum", showWarnings = FALSE, recursive = TRUE)
dir.create("output/fig", showWarnings = FALSE, recursive = TRUE)
out_files <- c(
  counts = "output/sum/reddit_display_counts_quarterly.csv",
  fig_up = "output/fig/reddit_upfront_by_geo.png",
  fig_dest = "output/fig/reddit_destination_lyft_nyc.png",
  fig_surge = "output/fig/reddit_surge_display.png",
  claims = "output/sum/reddit_display_claim_evidence.csv",
  recode = "output/sum/reddit_display_recode_agreement.csv",
  review = "output/sum/reddit_display_opus_review.csv"
)

raw <- arrow::read_parquet("clean_data/reddit_display_codes.parquet")
str(raw[, c("post_id", "created_local", "source", "coder", "feature", "status")])
stopifnot(identical(attr(raw$created_local, "tzone"), "America/New_York"))

pre_features <- c("pickup_eta", "rider_rating", "rider_name", "destination",
                  "trip_length_time", "direction", "upfront_total_pay",
                  "rider_fare_before", "trip_radar")

geo_group <- function(g) {
  case_when(g == "nyc5" ~ "nyc5",
            g %in% c("nyc_suburb", "nj") ~ "suburb_nj",
            g == "other_us" ~ "other_us",
            TRUE ~ NA_character_)
}

prep <- function(x) {
  x |>
    filter(relevant, !is.na(feature), !is.na(status),
           confidence %in% c("high", "med"),
           is.na(trip_type) | trip_type != "delivery") |>
    filter(!(feature %in% pre_features) |
             screen %in% c("request_card", "unknown") | feature == "trip_radar") |>
    mutate(geo_grp = geo_group(geo),
           year = as.integer(format(created_local, "%Y")),
           qtr = as.integer((as.integer(format(created_local, "%m")) - 1) %/% 3) + 1,
           quarter = sprintf("%d-Q%d", year, qtr),
           q_date = as.Date(sprintf("%d-%02d-01", year, 3 * (qtr - 1) + 1)),
           post_date = as.Date(format(created_local, "%Y-%m-%d")),
           row_id = row_number())
}

main <- prep(filter(raw, coder == "main"))
cat("Analysis rows (main coder):", nrow(main), " posts:", n_distinct(main$post_id), "\n")

# ---- 1. Quarterly counts -------------------------------------------------
counts <- main |>
  filter(platform %in% c("uber", "lyft")) |>
  mutate(geo_grp = coalesce(geo_grp, "excluded_non_us_unknown")) |>
  group_by(quarter, platform, geo_grp, feature, status, source) |>
  summarise(n_posts = n_distinct(post_id), .groups = "drop") |>
  pivot_wider(names_from = source, values_from = n_posts, values_fill = 0,
              names_prefix = "n_posts_") |>
  mutate(n_posts_text = if ("n_posts_text" %in% names(pick(everything()))) n_posts_text else 0L,
         n_posts_image = if ("n_posts_image" %in% names(pick(everything()))) n_posts_image else 0L) |>
  arrange(quarter, platform, geo_grp, feature, status)
write_csv(counts, out_files["counts"])

# ---- 2. Upfront pay by geo (positive control) -----------------------------
vlines <- tibble(
  platform = c("uber", "uber", "lyft", "uber"),
  d = as.Date(c("2022-02-01", "2022-07-01", "2022-10-01", "2025-11-01")),
  lab = c("Feb 2022", "Jul 2022", "Oct 2022", "Nov 2025 suburbs"))

up <- main |>
  filter(feature == "upfront_total_pay", platform %in% c("uber", "lyft"),
         !is.na(geo_grp), status %in% c("shown", "became_shown", "not_shown")) |>
  group_by(platform, geo_grp, q_date) |>
  summarise(n = n_distinct(post_id),
            share_shown = n_distinct(post_id[status != "not_shown"]) / n, .groups = "drop")

p_up <- ggplot(up, aes(q_date, share_shown, colour = geo_grp)) +
  geom_line() + geom_point(aes(size = n), alpha = 0.7) +
  geom_vline(data = vlines, aes(xintercept = d), linetype = "dashed", colour = "grey40") +
  facet_wrap(~platform, ncol = 1) +
  scale_y_continuous(limits = c(0, 1)) +
  labs(x = NULL, y = "Share of posts saying upfront pay is shown",
       colour = "Location", size = "Posts",
       title = "Upfront pay on the request: share of posts saying it is shown",
       subtitle = "Dashed lines: claimed rollout dates (2022-02, 2022-07 Uber; 2022-10 Lyft; 2025-11 Uber suburbs)",
       caption = "Reddit posts and screenshots, pre-acceptance screens. Self-selected sample: not prevalence.") +
  theme_minimal()
ggsave(out_files["fig_up"], p_up, width = 9, height = 7, dpi = 150)

# Positive control: other_us share before vs after the 2022 rollouts
pc <- main |>
  filter(feature == "upfront_total_pay", geo_grp == "other_us",
         platform %in% c("uber", "lyft"), status %in% c("shown", "became_shown", "not_shown")) |>
  mutate(period = case_when(post_date < as.Date("2022-01-01") ~ "pre_2022",
                            post_date < as.Date("2023-01-01") ~ "2022",
                            TRUE ~ "2023_on")) |>
  group_by(platform, period) |>
  summarise(n = n_distinct(post_id),
            share_shown = round(n_distinct(post_id[status != "not_shown"]) / n, 3),
            .groups = "drop")
cat("\nPOSITIVE CONTROL (other_us upfront shown share):\n"); print(as.data.frame(pc))

# ---- 3. Lyft NYC destination ----------------------------------------------
dest <- main |>
  filter(platform == "lyft", geo_grp == "nyc5", feature == "destination") |>
  group_by(quarter, q_date, status) |>
  summarise(n = n_distinct(post_id), .groups = "drop")
p_dest <- ggplot(dest, aes(q_date, n, colour = status)) +
  geom_line() + geom_point() +
  geom_vline(xintercept = as.Date(c("2022-11-01", "2024-07-01", "2024-10-01")),
             linetype = "dashed", colour = "grey40") +
  labs(x = NULL, y = "Posts", colour = "Destination status",
       title = "Lyft, NYC five boroughs: destination on the request",
       subtitle = "Dashed lines: claimed dates 2022-11 (shown), 2024-07 (removed), 2024-10 (85% gate)",
       caption = "Reddit posts and screenshots. Self-selected sample: not prevalence.") +
  theme_minimal()
ggsave(out_files["fig_dest"], p_dest, width = 9, height = 5, dpi = 150)

# ---- 4. Surge display ------------------------------------------------------
surge <- main |>
  filter(feature %in% c("surge_multiplier", "surge_plus_dollar"),
         platform %in% c("uber", "lyft"), status %in% c("shown", "became_shown")) |>
  mutate(area = if_else(geo_grp == "nyc5", "nyc5", "other"),
         area = coalesce(area, "other")) |>
  group_by(platform, area, year, feature) |>
  summarise(n = n_distinct(post_id), .groups = "drop")
p_surge <- ggplot(surge, aes(factor(year), n, fill = feature)) +
  geom_col(position = "dodge") +
  facet_grid(platform ~ area, scales = "free_y") +
  labs(x = NULL, y = "Posts saying surge is shown", fill = "Surge shown as",
       title = "Surge display: multiplier vs +$ add-on",
       caption = "Uber map badges like '1.2x' may be boosts (medium confidence). Not prevalence.") +
  theme_minimal()
ggsave(out_files["fig_surge"], p_surge, width = 9, height = 6, dpi = 150)

# ---- 5. Claim evidence (PROVISIONAL labels) --------------------------------
claims <- read_csv("docs/reddit_display_claims.csv", show_col_types = FALSE)

# One block per claim: platform(s), geo(s) (NULL = any), consistent/contradicting statuses,
# and whether the label is rule-based ("test") or descriptive only.
sh <- c("shown", "became_shown")
spec <- list(
  U1a = list(p = "uber", g = "nyc5", cons = "shown", contra = "not_shown"),
  U1b = list(p = "uber", g = "nyc5", cons = "shown", contra = "not_shown"),
  U1c = list(p = "uber", g = "nyc5", cons = "not_shown", contra = "shown"),
  U1d = list(p = "uber", g = "nyc5", cons = "not_shown", contra = sh),
  U2  = list(p = "uber", g = "nyc5", cons = "shown_if_gated", contra = "shown"),
  U3  = list(p = "uber", g = "nyc5", cons = "shown", contra = "not_shown"),
  U4a = list(p = "uber", g = "nyc5", cons = sh, contra = "not_shown"),
  U4b = list(p = "uber", g = "nyc5", cons = sh, contra = "not_shown", mode = "descriptive"),
  U5  = list(p = "uber", g = "nyc_suburb", cons = sh, contra = "not_shown"),
  U6  = list(p = "uber", g = "other_us", cons = sh, contra = "not_shown"),
  U7  = list(p = "uber", g = c("nyc_suburb", "nj"), cons = "became_hidden", contra = "shown"),
  U8  = list(p = "uber", g = "nyc5", cons = sh, contra = "not_shown", mode = "descriptive"),
  U9  = list(p = "uber", g = NULL, cons = c("shown_if_gated"), contra = character(0), mode = "descriptive"),
  L1  = list(p = "lyft", g = "nyc5", cons = "not_shown", contra = sh),
  L2a = list(p = "lyft", g = "nyc5", cons = "shown", contra = "not_shown"),
  L2b = list(p = "lyft", g = "nyc5", cons = "became_hidden", contra = "shown", widen = TRUE),
  L2c = list(p = "lyft", g = "nyc5", cons = "shown_if_gated", contra = "not_shown"),
  L2d = list(p = "lyft", g = "nyc5", cons = "shown", contra = "not_shown"),
  L2e = list(p = "lyft", g = "nyc5", cons = "shown", contra = "not_shown", mode = "descriptive"),
  L3  = list(p = "lyft", g = "other_us", cons = sh, contra = "not_shown"),
  L4  = list(p = "lyft", g = NULL, cons = c("became_hidden", "not_shown"), contra = "shown"),
  G1a = list(p = c("uber", "lyft"), g = "nyc5", cons = "not_shown", contra = "shown"),
  G1b = list(p = c("uber", "lyft"), g = "nyc5", cons = "shown", contra = "not_shown", mode = "descriptive"),
  G2  = list(p = c("uber", "lyft"), g = NULL, cons = sh, contra = "not_shown")
)
stopifnot(setequal(names(spec), claims$claim_id))

month_start <- function(x) as.Date(paste0(x, "-01"))
month_end <- function(x) seq(month_start(x), by = "month", length.out = 2)[2] - 1

rows_for_claim <- function(cl, s) {
  from <- month_start(cl$date_from); to <- month_end(cl$date_to)
  if (isTRUE(s$widen)) { from <- seq(from, by = "-1 month", length.out = 2)[2]; to <- to + 31 }
  x <- main |>
    filter(feature == cl$feature, platform %in% s$p, post_date >= from, post_date <= to)
  if (!is.null(s$g)) x <- filter(x, geo %in% s$g)
  x |> mutate(side = case_when(status %in% s$cons ~ "consistent",
                               status %in% s$contra ~ "contradicting",
                               TRUE ~ "other"))
}

fmt_links <- function(x, n = 3) {
  paste(head(unique(x$permalink), n), collapse = " ; ")
}

claim_rows <- list(); evid_rows <- list()
for (i in seq_len(nrow(claims))) {
  cl <- claims[i, ]; s <- spec[[cl$claim_id]]
  x <- rows_for_claim(cl, s)
  side <- function(lbl) filter(x, side == lbl)
  cons <- side("consistent"); contra <- side("contradicting")
  n_cons <- n_distinct(cons$post_id); n_contra <- n_distinct(contra$post_id)
  label <- case_when(
    !is.null(s$mode) ~ "descriptive (no verdict rule)",
    n_cons + n_contra < 2 ~ "silent",
    n_contra == 0 & n_cons >= 2 ~ "supported",
    n_cons == 0 & n_contra >= 2 ~ "contradicted",
    TRUE ~ "mixed")
  rng <- function(z) if (nrow(z)) as.character(range(z$post_date)) else c(NA, NA)
  claim_rows[[i]] <- tibble(
    claim_id = cl$claim_id, claimed_status = cl$claimed_status, feature = cl$feature,
    n_consistent = n_cons,
    n_consistent_image = n_distinct(cons$post_id[cons$source == "image"]),
    n_consistent_text = n_distinct(cons$post_id[cons$source == "text"]),
    n_contradicting = n_contra,
    n_contradicting_image = n_distinct(contra$post_id[contra$source == "image"]),
    n_contradicting_text = n_distinct(contra$post_id[contra$source == "text"]),
    first_consistent = rng(cons)[1], last_consistent = rng(cons)[2],
    first_contradicting = rng(contra)[1], last_contradicting = rng(contra)[2],
    permalinks_consistent = fmt_links(arrange(cons, post_date)),
    permalinks_contradicting = fmt_links(arrange(contra, post_date)),
    label_provisional = label)
  if (nrow(contra)) evid_rows[[length(evid_rows) + 1]] <-
    mutate(contra, review_reason = paste0("contradicts_", cl$claim_id))
}
claim_evidence <- bind_rows(claim_rows)
write_csv(claim_evidence, out_files["claims"])
cat("\nPROVISIONAL claim labels:\n")
print(as.data.frame(select(claim_evidence, claim_id, n_consistent, n_contradicting, label_provisional)))

# ---- 6. Recode agreement ---------------------------------------------------
recode <- raw |> filter(coder == "recode", source == "text")
rec_ids <- unique(recode$post_id)
main_all <- raw |> filter(coder == "main", source == "text", post_id %in% rec_ids)

post_state <- function(x, feat) {
  s <- x |> filter(relevant, feature == feat, !is.na(status)) |>
    group_by(post_id) |> summarise(st = paste(sort(unique(status)), collapse = "|"), .groups = "drop")
  tibble(post_id = rec_ids) |> left_join(s, by = "post_id") |> mutate(st = coalesce(st, "absent"))
}
post_surge <- function(x) {
  s <- x |> filter(relevant, feature %in% c("surge_multiplier", "surge_plus_dollar")) |>
    group_by(post_id) |> summarise(st = paste(sort(unique(feature)), collapse = "|"), .groups = "drop")
  tibble(post_id = rec_ids) |> left_join(s, by = "post_id") |> mutate(st = coalesce(st, "absent"))
}
kappa <- function(a, b) {
  lv <- union(a, b); tb <- table(factor(a, lv), factor(b, lv)); n <- sum(tb)
  po <- sum(diag(tb)) / n; pe <- sum(rowSums(tb) * colSums(tb)) / n^2
  c(n = n, pct_agree = po, kappa = if (pe < 1) (po - pe) / (1 - pe) else NA_real_)
}
agree_row <- function(name, m, r) {
  j <- inner_join(m, r, by = "post_id", suffix = c("_main", "_recode"))
  all_k <- kappa(j$st_main, j$st_recode)
  both <- filter(j, st_main != "absent", st_recode != "absent")
  both_k <- if (nrow(both) > 1) kappa(both$st_main, both$st_recode) else c(n = nrow(both), pct_agree = NA, kappa = NA)
  tibble(feature = name, n_posts = all_k[["n"]], pct_agree = all_k[["pct_agree"]], kappa = all_k[["kappa"]],
         n_both_coded = both_k[["n"]], pct_agree_both = both_k[["pct_agree"]], kappa_both = both_k[["kappa"]])
}
agreement <- bind_rows(
  lapply(c("destination", "upfront_total_pay", "rate_card", "rider_fare_after"),
         function(f) agree_row(f, post_state(main_all, f), post_state(recode, f))),
  agree_row("surge_type", post_surge(main_all), post_surge(recode))) |>
  mutate(across(where(is.numeric), ~ round(.x, 3)))
write_csv(agreement, out_files["recode"])
cat("\nRECODE AGREEMENT (all relevant rows, no confidence filter; absent is a category):\n")
print(as.data.frame(agreement))
if (any(agreement$kappa < 0.6, na.rm = TRUE) | any(agreement$kappa_both < 0.6, na.rm = TRUE))
  cat("WARNING: kappa below 0.6 on at least one feature; report it, do not revise codebook.\n")

# ---- 7. Opus review list ---------------------------------------------------
review <- bind_rows(
  main |> filter(source == "image", geo == "nyc5", screen %in% c("request_card", "receipt_earnings")) |>
    mutate(review_reason = "nyc5_image_request_or_receipt"),
  main |> filter(geo == "nyc5", status %in% c("became_shown", "became_hidden")) |>
    mutate(review_reason = "nyc5_status_change"),
  bind_rows(evid_rows)) |>
  group_by(row_id) |>
  summarise(review_reason = paste(unique(review_reason), collapse = ";"),
            across(c(source, post_id, permalink, image_file, post_date, platform, geo,
                     feature, status, screen, confidence, quote), first), .groups = "drop") |>
  arrange(post_date, post_id) |>
  select(-row_id)
write_csv(review, out_files["review"])

# ---- Verify outputs --------------------------------------------------------
sz <- file.size(out_files)
print(data.frame(file = out_files, bytes = sz, row.names = NULL))
stopifnot(all(!is.na(sz) & sz > 0))
cat("Rows: counts", nrow(counts), "| claims", nrow(claim_evidence),
    "| agreement", nrow(agreement), "| opus review", nrow(review), "\n")
