# Session: 2026-12-30 â€” fare, driver pay and driver share under rain, Uber vs Lyft

## Objective
Execute `.claude/plans/fare-pay-rain-uber-lyft-2021.md`.

## Changes Made
- `code/analysis/fare_pay_rain_uber_lyft.r`: extracted verbatim from the plan appendix.

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Spec, rain cut and weights as written in the plan | Plan section 8 |

## Verification Results
- [x] Smoke test matches plan (1,322,774 cells; listed gap coefficients agree)
- [x] 12 full runs exit 0, no warnings (main: 103,616,334 cells, 165,634,390 trips, 365 dates, 261 zones)
- [x] Tables and figure written; tables compile with no overfull boxes; figure inspected

## Open Questions / Blockers
- Existing files committed (1a16a51); work is on branch `fare-pay-rain-2021`. New files not committed.

## Next Steps
- Commit the new script, log and outputs if wanted; add \input lines in Overleaf.

## Results (rain at both ends, main spec; SE)
| | Lyft | Uber | Uber - Lyft |
|---|---|---|---|
| Fare ($) | 1.616 (0.274) | 2.012 (0.319) | 0.396 (0.232) |
| Driver pay ($) | 0.810 (0.112) | 1.588 (0.271) | 0.778 (0.210) |
| Fare - pay ($) | 0.806 (0.246) | 0.424 (0.137) | -0.382 (0.233) |
| Pay / fare, dollar weighted | -0.019 (0.008) | -0.005 (0.006) | 0.015 (0.009) |

`month_fe` is nearly identical to `main`. Lyft's share fall is not significant with the unweighted mean of trip ratios.

## Follow-up (user request): tables into the paper
- Dropped from reporting: trip-ratio mean, no Ida (1-2 Sep), per 10 mm/h. Their `.rds` files remain in `output/reg/fare_pay_rain_2021/`.
- Added "Estimation" text and two tables to `docs/riders_on_the_storm.tex` (no results discussion); main table tabcolsep 2pt.
- Pushed `17f594c` to GitHub `main` (paper + 2 tables only). The other session's uncommitted citation edits were not pushed; they remain in the working copy along with the new section.
- The script itself is not committed.
- Overleaf's pull conflicted with user edits to the old section 2.2 (branch `overleaf-2026-12-31-1652`). Merged into `main` as `265d46c`: new equations and tables kept, the user's Overleaf wording kept as `%` comments.

## Next Steps
- User: click Continue in Overleaf, pull, and confirm the tables appear.
- Commit the script, figure, CSV, tables and this log on `fare-pay-rain-2021` (not yet committed).
- Local branch does not contain `17f594c` / `265d46c`. Commit the local paper and bib edits, then merge `origin/main`; expect a possible conflict in section 2.2 of `docs/riders_on_the_storm.tex`.
- "two OLS regressions" in section 2.2 vs. weighted least squares on cell means: user to decide wording.

---
**[COMPACTION NOTE — 2026-12-31T17:54:23Z]**  
Auto-compact triggered. Active plan: `brattle-slides-7-21-22-and-case-notes.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---

---
**[COMPACTION NOTE — 2027-01-01T21:59:42Z]**  
Auto-compact triggered. Active plan: `brattle-dyson-style.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---
