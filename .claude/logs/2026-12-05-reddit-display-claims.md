# Session: 2026-12-05 — Test the "what drivers see" claims against Reddit posts

## Objective
Test each dated claim in the Claude Doc section "What drivers see before accepting a ride"
(EhPNrPeNJWt5Zh6VP9LWx3, rev 36) against the Arctic Shift Reddit posts, and give each a verdict:
supported, contradicted, mixed or silent. Plan: `.claude/plans/reddit-app-display-claims-test.md`.

## Key context
- Posts: clean_data/reddit_nyc_driver_posts.parquet (102,569 rows; 3,101 nyc_flag).
- Images: raw_data/reddit/images/ (10,059 files). NYC-flag posts: 648 posts, 676 viewable files, ~215 MB.
- Candidate sizing (2026-12-05): 2,635 posts match the narrow display regex (149 of them NYC).
- No OCR on the machine; no ANTHROPIC_API_KEY set.

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Screenshots: NYC-post images only, viewed by Claude | User choice; no OCR, and cost |
| Text: regex candidates, then subagents code to a fixed codebook; 10% blind recode | User choice; regex alone cannot tell shown from not shown |
| Positive controls: Uber (Jul 2022) and Lyft (Oct 2022) national upfront rollouts in non-NYC posts | A null result in NYC is uninformative unless the method finds the known breaks |

## Verification Results
- [ ] Candidates parquet
- [ ] Codes parquet, enums valid
- [ ] Kappa >= 0.6
- [ ] Positive controls show the 2022 break

## Open Questions / Blockers
- Uncommitted work on the branch: asked the user whether to commit first.

## Next Steps
- Step 1: claims register.
