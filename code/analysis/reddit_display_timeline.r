# ============================================================
# Script: reddit_display_timeline.r
# Purpose: Tabulate hand-coded Reddit posts/screenshots on what NYC-area Uber and
#          Lyft drivers saw in the app; test the dated claims in
#          docs/reddit_display_claims.csv, after applying the hand review of flagged rows.
# Inputs: clean_data/reddit_display_codes.parquet
#         docs/reddit_display_claims.csv
#         docs/reddit_display_review_decisions.csv (user review of flagged rows)
# Outputs: output/sum/reddit_display_counts_quarterly.csv
#          output/fig/reddit_upfront_by_geo.png
#          output/fig/reddit_destination_lyft_nyc.png
#          output/fig/reddit_surge_display.png
#          output/sum/reddit_display_claim_evidence.csv
#          output/sum/reddit_display_claims.csv, .tex (verdict table)
#          output/sum/reddit_display_change_dates.csv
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
# Author: EK  Date: 2026-12-06; review decisions and verdicts added 2026-12-11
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
  verdict_csv = "output/sum/reddit_display_claims.csv",
  verdict_tex = "output/sum/reddit_display_claims.tex",
  dates = "output/sum/reddit_display_change_dates.csv",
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

# ---- 0. Apply the review decisions (2026-12-11) ---------------------------
# docs/reddit_display_review_decisions.csv: the user's decision on each of the 69
# flagged rows, after an Opus pre-review (docs/reddit_display_prereview_calls.csv).
# decision == "accept" applies my_call; "keep"/"other" leave the coder's code.
# Rows are matched on post_id + image_file + feature + coder status.
dec <- read_csv("docs/reddit_display_review_decisions.csv", show_col_types = FALSE,
                col_types = cols(.default = col_character()))
stopifnot(nrow(dec) == 69, all(!is.na(dec$decision)))
dec <- dec |> mutate(action = if_else(decision == "accept", my_call, "none"))
row_key <- function(p, i, f, s) paste(p, coalesce(i, ""), f, s, sep = "|")
main <- main |> mutate(rkey = row_key(post_id, image_file, feature, status))
dec <- dec |> mutate(rkey = row_key(post_id, image_file, feature, coder_status))
unmatched <- setdiff(dec$rkey, main$rkey)
if (length(unmatched)) stop("Decision rows not found in analysis rows: ", paste(unmatched, collapse = ", "))

# Whole posts out: deliveries (all screens of the post are deliveries) and duplicate posts.
drop_posts <- dec |>
  filter(action == "duplicate" | (action == "not_relevant" & grepl("delivery", my_corrected))) |>
  pull(post_id) |> unique()
# Single rows out: unclear, wrong feature, out of scope, and bonus rows that report
# bonuses not being offered (availability), which says nothing about what the app shows.
drop_rows <- dec |>
  filter(action %in% c("unclear", "wrong_feature", "not_relevant") |
           (action == "artefact_of_rule" & feature == "bonus_quest_streak")) |>
  pull(rkey)
# Status fix: a 45+ min long-trip flag is what U2 says non-gated drivers see.
fix_status <- dec |> filter(action == "artefact_of_rule", grepl("^status = ", my_corrected)) |>
  transmute(rkey, new_status = sub("^status = (\\w+).*", "\\1", my_corrected))
fix_conf <- dec |> filter(action == "agree", grepl("^confidence = ", my_corrected)) |>
  transmute(rkey, new_conf = sub("^confidence = (\\w+).*", "\\1", my_corrected))

n0 <- nrow(main)
main <- main |>
  filter(!post_id %in% drop_posts, !rkey %in% drop_rows) |>
  left_join(fix_status, by = "rkey") |> left_join(fix_conf, by = "rkey") |>
  mutate(status = coalesce(new_status, status), confidence = coalesce(new_conf, confidence)) |>
  select(-new_status, -new_conf)
cat("Review decisions: dropped", n0 - nrow(main), "rows (", length(drop_posts), "whole posts );",
    nrow(fix_status), "status fixes;", nrow(fix_conf), "confidence fixes\n")
reviewed_keys <- dec$rkey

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

# ---- 5. Claim evidence and verdicts (after review) -------------------------
# Verdict rule (plan step 6): supported = >=2 consistent posts, none against;
# contradicted = >=2 against, none consistent; mixed = both; silent = <2 relevant posts.
# Every contradicting row should have been reviewed; unreviewed ones are counted.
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
  # U5/U6: rollout claims. "Not yet" posts during the rollout are not against the claim
  # (review: U5 contras all on launch day 2025-11-05; U6 contras from non-pilot cities
  # before the Jul 2022 national rollout). contra_from = first date a not_shown post counts.
  U5  = list(p = "uber", g = "nyc_suburb", cons = sh, contra = "not_shown", contra_from = "2025-11-06"),
  U6  = list(p = "uber", g = "other_us", cons = sh, contra = "not_shown", contra_from = "2022-08-01"),
  U7  = list(p = "uber", g = c("nyc_suburb", "nj"), cons = "became_hidden", contra = "shown"),
  # U8 is about reservations; these two posts describe ordinary requests (review rows 50, 55).
  U8  = list(p = "uber", g = "nyc5", cons = sh, contra = "not_shown", mode = "descriptive",
             excl = c("1g1kkll", "1kgsuve")),
  U9  = list(p = "uber", g = NULL, cons = c("shown_if_gated"), contra = character(0), mode = "descriptive"),
  L1  = list(p = "lyft", g = "nyc5", cons = "not_shown", contra = sh),
  # L2a: a post reporting the destination newly appeared also shows it was shown (user, 2026-12-11).
  L2a = list(p = "lyft", g = "nyc5", cons = sh, contra = "not_shown"),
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
  if (!is.null(s$excl)) x <- filter(x, !post_id %in% s$excl)
  cf <- if (is.null(s$contra_from)) as.Date("1900-01-01") else as.Date(s$contra_from)
  x |> mutate(side = case_when(status %in% s$cons ~ "consistent",
                               status %in% s$contra & post_date >= cf ~ "contradicting",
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
    n_contradicting_unreviewed = n_distinct(contra$post_id[!contra$rkey %in% reviewed_keys]),
    verdict = label)
  if (nrow(contra)) evid_rows[[length(evid_rows) + 1]] <-
    mutate(contra, review_reason = paste0("contradicts_", cl$claim_id))
}
claim_evidence <- bind_rows(claim_rows)
write_csv(claim_evidence, out_files["claims"])
cat("\nClaim verdicts (after review):\n")
print(as.data.frame(select(claim_evidence, claim_id, n_consistent, n_contradicting,
                           n_contradicting_unreviewed, verdict)))

# ---- 5b. Verdict table (csv + tex) -----------------------------------------
# Review notes: facts established in the 2026-12-11 review of the flagged rows.
review_notes <- c(
  U2  = "45+ min long-trip flags recoded as consistent",
  U5  = "Launch-day (2025-11-05) 'not yet' posts not counted against",
  U6  = "Not-shown posts before Aug 2022 (non-pilot cities) not counted against",
  U8  = "Two posts on ordinary requests moved to U1d",
  L2c = "Lyft help screen dates the 85% gate to 1 Jul 2024 (post 1dtikad)",
  L4  = "Two 'surge' posts with no % or $ detail dropped",
  G1b = "NYC receipts on both apps show rider fare and platform fee",
  G2  = "Posts saying bonuses were not offered dropped (availability, not display)")
verdicts <- claims |>
  select(claim_id, platform, geo, feature, claimed_status, date_from, date_to, claim_text) |>
  left_join(select(claim_evidence, claim_id, starts_with("n_"), first_consistent, last_consistent,
                   first_contradicting, last_contradicting, verdict), by = "claim_id") |>
  mutate(review_note = coalesce(unname(review_notes[claim_id]), ""))
write_csv(verdicts, out_files["verdict_csv"])

tex_esc <- function(x) {
  x <- gsub("\\\\", "\\\\textbackslash{}", x)
  x <- gsub("([&%$#_{}])", "\\\\\\1", x)
  x <- gsub("~", "\\\\textasciitilde{}", x)
  gsub(">=", "$\\\\geq$", x)
}
span <- function(a, b) ifelse(is.na(a), "--", ifelse(substr(a, 1, 7) == substr(b, 1, 7),
                              substr(a, 1, 7), paste0(substr(a, 1, 7), " to ", substr(b, 1, 7))))
tex_rows <- verdicts |>
  mutate(where = paste(platform, geo, sep = ", "),
         n_c = sprintf("%d (%d/%d)", n_consistent, n_consistent_image, n_consistent_text),
         n_x = sprintf("%d (%d/%d)", n_contradicting, n_contradicting_image, n_contradicting_text),
         dates = paste0(span(first_consistent, last_consistent), " / ",
                        span(first_contradicting, last_contradicting))) |>
  transmute(line = paste(tex_esc(claim_id), tex_esc(where), tex_esc(claim_text),
                         tex_esc(claimed_status), tex_esc(verdict), n_c, n_x, tex_esc(dates),
                         tex_esc(review_note), sep = " & ")) |>
  pull(line)
tex <- c(
  "\\begin{table}[htbp]",
  "\\caption{What NYC-area drivers saw in the Uber and Lyft apps: dated claims tested against Reddit posts}",
  "\\label{tab:reddit_display_claims}",
  "\\centering\\scriptsize",
  "\\begin{adjustbox}{max width=\\textwidth}",
  "\\begin{tabular}{l l p{5.5cm} l l r r l p{4cm}}",
  "\\hline",
  "Claim & Where & Claim (from the doc) & Claimed & Verdict & Consistent & Against & Dates (consistent / against) & Review note \\\\",
  "\\hline",
  paste0(tex_rows, " \\\\"),
  "\\hline",
  "\\end{tabular}",
  "\\end{adjustbox}",
  "\\par\\smallskip\\parbox{\\textwidth}{\\scriptsize \\textit{Notes:} Counts are distinct Reddit posts (r/uberdrivers, r/lyftdrivers, 2019--2026), with screenshot/text posts in parentheses. Rows coded relevant with high or medium confidence; deliveries excluded; pre-acceptance features only from request cards or unspecified screens. Every row counted against a claim, and every NYC request-card or receipt screenshot, was re-checked by hand; corrections are in docs/reddit\\_display\\_review\\_decisions.csv. Verdict rule: supported = at least 2 consistent posts and none against; contradicted = at least 2 against and none consistent; mixed = both; silent = fewer than 2 relevant posts; descriptive = no test rule. Reddit is a self-selected sample: counts date and confirm features, they do not measure prevalence.}",
  "\\end{table}")
writeLines(tex, out_files["verdict_tex"])

# ---- 5c. Dating the claimed changes ----------------------------------------
# For each claim about a change, the latest post still in the old state and the earliest
# post in the new state, over the whole sample, in the claim's platform and location.
change_spec <- list(
  U5  = "show", U6 = "show", L3 = "show", L2a = "show",
  U7  = "hide", L2b = "hide", L4 = "hide")
old_new <- list(show = list(old = "not_shown", new = c("shown", "became_shown")),
                hide = list(old = "shown", new = c("not_shown", "became_hidden")))
change_dates <- bind_rows(lapply(names(change_spec), function(id) {
  cl <- filter(claims, claim_id == id); s <- spec[[id]]; on <- old_new[[change_spec[[id]]]]
  x <- main |> filter(feature == cl$feature, platform %in% s$p)
  if (!is.null(s$g)) x <- filter(x, geo %in% s$g)
  old <- filter(x, status %in% on$old); new <- filter(x, status %in% on$new)
  lo <- if (nrow(old)) max(old$post_date) else as.Date(NA)
  fn <- if (nrow(new)) min(new$post_date) else as.Date(NA)
  # Bracket: first new-state post on/after the claimed month, and the last old-state
  # post before it. New-state posts before the claimed month are counted (unreviewed).
  z <- new$post_date[new$post_date >= month_start(cl$date_from)]
  fa <- if (length(z)) min(z) else as.Date(NA)
  ob <- old$post_date[!is.na(fa) & old$post_date < fa]
  lb <- if (length(ob)) max(ob) else as.Date(NA)
  tibble(claim_id = id, platform = paste(s$p, collapse = "+"),
         geo = if (is.null(s$g)) "any" else paste(s$g, collapse = "+"),
         feature = cl$feature, change = change_spec[[id]], claimed_from = cl$date_from,
         n_old_state = n_distinct(old$post_id), last_old_state = lo,
         n_new_state = n_distinct(new$post_id), first_new_state = fn,
         n_new_before_claim = n_distinct(new$post_id[new$post_date < month_start(cl$date_from)]),
         last_old_before_new = lb, first_new_after_claim = fa,
         overlap = !is.na(lo) & !is.na(fn) & lo > fn,
         link_last_old = if (nrow(old)) old$permalink[which.max(old$post_date)] else NA_character_,
         link_first_new = if (nrow(new)) new$permalink[which.min(new$post_date)] else NA_character_)
}))
write_csv(change_dates, out_files["dates"])
cat("\nChange dating (overlap = old-state posts continue after the first new-state post):\n")
print(as.data.frame(select(change_dates, claim_id, geo, claimed_from, n_new_before_claim,
                           last_old_before_new, first_new_after_claim, last_old_state, overlap)))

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
# The list was reviewed on 2026-12-11 and the decisions file refers to it, so it is
# frozen: written only if absent. Rows built here are after the review corrections.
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
if (!file.exists(out_files["review"])) write_csv(review, out_files["review"]) else
  cat("Review list exists (frozen, reviewed 2026-12-11); not overwritten.\n")

# ---- Verify outputs --------------------------------------------------------
sz <- file.size(out_files)
print(data.frame(file = out_files, bytes = sz, row.names = NULL))
stopifnot(all(!is.na(sz) & sz > 0))
cat("Rows: counts", nrow(counts), "| claims", nrow(claim_evidence), "| change dates", nrow(change_dates),
    "| agreement", nrow(agreement), "| opus review", nrow(review), "\n")
