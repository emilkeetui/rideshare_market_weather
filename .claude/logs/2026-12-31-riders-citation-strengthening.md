# Session: 2026-12-31 — riders_on_the_storm.tex: thin citations

## Objective
Replace weak or unconfirmed statements in docs/riders_on_the_storm.tex with confirmed ones.

## Changes Made
- docs/riders_on_the_storm.tex: rewrote the pay-floor, offer-screen, receipt/share, toll, cost, multi-homing,
  survey, storm and price-cap paragraphs; removed [Weak] notes and resolved % CHECK comments.
- io_short_paper.bib: added reddit_1g1kkll, reddit_1kgsuve, reddit_16w892f, nyag2014, techcrunch2017, uber_pro2019, lyft_ar.

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Dropped "stay OFF THE STREETS", "few drivers willing", "2,346 posts / five storm posts" | Comment text and count not recoverable; Arctic Shift returned HTTP 500 |
| Driver share = sum(driver_pay)/sum(base_passenger_fare), both > 0 | Old figures had no stated filter and did not all reproduce |
| Multi-homing in vehicles (61-68% Uber, 85-86% Lyft) | Old 50-60% / 80% contradicted the project's own table |

## Verification Results
- [x] Compiles (pdflatex + bibtex, scratchpad build), no undefined citations
- [x] claim-verifier: no FAIL; qualifiers applied (80% Nassau cutoff, 1kgsuve scope, dropped "multiplier badges"). Also removed leftover old floor text and a [Weak] fragment left by the edit script.

## Open Questions / Next Steps
- NYC Uber Pro terms for trip duration/direction (only AU 2019 announcement and suburban posts).
- Uncommitted; not committed without user approval.
- Later, at user request: restored "stay OFF THE STREETS" and "few drivers willing" quotes (unverified; %% CHECK comment in tex), removed evidence-strength commentary.
