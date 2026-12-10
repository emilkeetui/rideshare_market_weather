# ============================================================
# Script: multiapp_overlap.r
# Purpose: Figure and annual table of the number and share of HVFHV vehicles dispatched by
#          BOTH Uber and Lyft in a month, 2019-2026, from TLC aggregates (inclusion-exclusion,
#          bounds before Via exits in 2021-11; point-identified after). Descriptive only.
# Inputs: clean_data/tlc_multiapp_overlap_monthly.parquet (code/build/build_multiapp_overlap.py)
# Outputs: output/fig/uber_lyft_vehicle_overlap_2019_2026.png
#          output/sum/uber_lyft_vehicle_overlap_2019_2026.tex
# Timezone: none -- monthly calendar aggregates (month_date = first of month).
# Author: EK  Date: 2026-12-04
# ============================================================

suppressPackageStartupMessages({ library(arrow); library(dplyr); library(tidyr); library(ggplot2) })
source("code/analysis/fhv_reg.r")  # wrap_for_beamer()

df <- read_parquet("clean_data/tlc_multiapp_overlap_monthly.parquet") |>
  mutate(month_date = as.Date(month_date), year = as.integer(substr(month, 1, 4)))
stopifnot(nrow(df) > 0, all(df$overlap_lo <= df$overlap_hi))
flagged <- df$month[df$trip_gap_flag]
cat("Excluded (trip-consistency gate failed):", paste(flagged, collapse = ", "), "\n")
use <- filter(df, !trip_gap_flag)

# --- figure: three shares, bound band where not point-identified ---
long <- bind_rows(
  transmute(use, month_date, measure = "On both, share of Uber or Lyft fleet", lo = share_union_lo, hi = share_union_hi),
  transmute(use, month_date, measure = "Uber vehicles also on Lyft",          lo = share_uber_lo,  hi = share_uber_hi),
  transmute(use, month_date, measure = "Lyft vehicles also on Uber",          lo = share_lyft_lo,  hi = share_lyft_hi))
p <- ggplot(long, aes(month_date, colour = measure, fill = measure)) +
  geom_ribbon(aes(ymin = lo, ymax = hi), alpha = 0.25, colour = NA) +
  geom_line(aes(y = (lo + hi) / 2), linewidth = 0.6) +
  geom_vline(xintercept = as.Date(c("2021-09-01", "2021-11-01")), linetype = c("dashed", "dotted"), colour = "grey40") +
  annotate("text", x = as.Date("2021-08-15"), y = 0.97, label = "Ida", hjust = 1, size = 3) +
  annotate("text", x = as.Date("2021-11-15"), y = 0.97, label = "Via exits:\nexact after", hjust = 0, size = 3) +
  scale_y_continuous(limits = c(0, 1), labels = scales::percent) +
  scale_x_date(date_breaks = "1 year", date_labels = "%Y") +
  labs(x = NULL, y = "Share of vehicles dispatched by both Uber and Lyft in the month",
       colour = NULL, fill = NULL,
       caption = "Bands: sharp bounds while Via/Juno operate; line = midpoint. Source: TLC FHV Base Aggregate Report (2v9c-2k7f), TLC Industry Indicators (v6kb-cqej).") +
  theme_classic(base_size = 10) + theme(legend.position = "bottom")
ggsave("output/fig/uber_lyft_vehicle_overlap_2019_2026.png", p, width = 9, height = 5, dpi = 300)

# --- annual table (means of monthly values) ---
fmt_n  <- function(x) formatC(round(x), format = "d", big.mark = ",")
fmt_rg <- function(lo, hi, f) ifelse(abs(hi - lo) < 1e-9 * pmax(1, abs(hi)), f(lo), paste0(f(lo), "--", f(hi)))
fmt_p  <- function(x) sprintf("%.2f", x)
ann <- use |> group_by(year) |>
  summarise(n_months = n(), across(c(veh_uber, veh_lyft, veh_industry, overlap_lo, overlap_hi,
                                     starts_with("share_"), drivers_per_vehicle), mean), .groups = "drop")
rows <- with(ann, sprintf("%d & %d & %s & %s & %s & %s & %s & %s & %s \\\\", year, n_months,
  fmt_n(veh_uber), fmt_n(veh_lyft), fmt_n(veh_industry), fmt_rg(overlap_lo, overlap_hi, fmt_n),
  fmt_rg(share_union_lo, share_union_hi, fmt_p), fmt_rg(share_uber_lo, share_uber_hi, fmt_p),
  fmt_rg(share_lyft_lo, share_lyft_hi, fmt_p)))
tex_lines <- c("\\begin{tabular}{lrrrrrrrr}", "\\toprule",
  "Year & Months & Uber veh. & Lyft veh. & All HV veh. & On both & Share of U$\\cup$L & Share of Uber & Share of Lyft \\\\",
  "\\midrule", rows, "\\bottomrule", "\\end{tabular}",
  paste0("\\\\[2pt]\\parbox{\\linewidth}{\\footnotesize Notes: descriptive. Unit is vehicles, not drivers: ",
    "company counts are unique vehicles dispatched in the month (TLC FHV Base Aggregate Report, NYC Open Data 2v9c-2k7f); ",
    "All HV veh.\\ is unique vehicles in the High Volume class (TLC Industry Indicators, v6kb-cqej); both accessed 2026-10-02. ",
    "Industry unique drivers per vehicle averages ", sprintf("%.3f", mean(use$drivers_per_vehicle)), ". ",
    "Entries are annual means of monthly values. On both $= |U \\cap L|$ by inclusion--exclusion: ",
    "with $E = U + L + V + J - T$, $\\max(0, E - V - J) \\le |U \\cap L| \\le \\min(E, U, L)$; ",
    "ranges are these bounds while Via (to 2021-10) or Juno (to 2019-11) operate, single values are exact. ",
    "Shares: of the Uber$\\cup$Lyft fleet, of Uber's fleet, of Lyft's fleet. ",
    "Months excluded because company-summed trips differ from industry trips by more than 2\\%: ",
    paste(flagged, collapse = ", "), " (all other months agree within ",
    sprintf("%.1f", 100 * max(abs(use$trip_gap_rel))), "\\%). ",
    "2026 covers January--April. Monthly shares understate the share of vehicles ever on both apps over a longer horizon, which these aggregates do not identify.}"))
tex_path <- "output/sum/uber_lyft_vehicle_overlap_2019_2026.tex"
writeLines(tex_lines, tex_path)
wrap_for_beamer(tex_path)
print(as.data.frame(ann), digits = 3)
