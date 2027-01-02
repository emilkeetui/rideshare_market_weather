# Session: 2027-01-01 — rain-intensity table (5 categories), fare / driver pay / pay ratio

## Objective
Implement `.claude/plans/rain-intensity-fare-pay-table-2021.md`.

## Changes Made
- Committed prior work first (7399ec2, user approved; not pushed).
- code/analysis/fare_pay_rain_uber_lyft.r: spec `bins`, mode `bins_table` (plan appendix).

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Cuts 0.1 / 2.5 / 7.6 / 25 mm per hour; same FE, weights, clustering as Table 1 | per plan, fixed before results |

## Verification Results
- [x] Smoke test matched plan reference values (1,322,774 cells).
- [x] Full runs: exit 0, 103,616,334 cells, 365 dates, 261 zones, 165,634,390 trips; support and means match plan.
- [x] Table built; paper subsection + Table 3 added (before the new competition section); scratch compile clean, fits one page.
- [ ] "vcov not PSD" in BOTH full bins runs (1 direction floored per outcome, 2 for driver_share trip ratio; main runs: none).
      Floored directions load on extreme-rain, miles and rain_o1 terms; driver_pay's mostly on minutes.

## Open Questions
- Are the two-way clustered SEs for `bins` reliable? Compare with one-way (date) clustering if wanted.
- Month-FE version of bins not run (offer). Overleaf/GitHub main merge not done (ask).
- Nothing after commit 7399ec2 is committed.
