# Session: 2026-12-05 â€” Test the "what drivers see" claims against Reddit posts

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

## Progress 2026-12-06
- User chose: commit Reddit work first -> a1832d8 (multiapp-overlap files left untracked).
- Step 1: docs/reddit_display_claims.csv, 25 claims from doc rev 36 (U1a-U9, L1-L4, G1a/G1b, G2). Split G1: the doc's
  "rider pays / platform cut" row is pre-acceptance; the after-trip receipt is an OPEN item, not a doc claim.
- Codebook: docs/reddit_display_codebook.md (added rider_fare_before, trip_radar, status shown_if_gated).
- Step 2: select_reddit_display_candidates.py -> clean_data/reddit_display_candidates.parquet, 5,538 posts
  (nyc 2,959; nyc+display 142; display-only 2,437), 37 batches of 150; batch text in scratchpad display_batches/.
  Image file names come from the files on disk (not the manifest URL) so extensions match.
- NYC screenshots: 676 files from 479 posts (earlier "648 posts" counted 404 rows too); 17 batches in scratchpad img_batches/.
- Merge script written: code/build/build_reddit_display_codes.py (enum validation, joins candidates).
- Text coding (Sonnet) running: batches 000-003 done (~3-4 min, ~95k tokens each); then 3 batches per agent.
  Image coding (Opus) batches 00-03 running.
- PAUSED 2026-12-06: account 5-hour usage limit hit (resets 4am America/New_York); all running agents stopped.
  Done: text batches 000-024 (25/37; 022-024 checked: full coverage, valid JSON); image batches 00-03 (4/17).
  To do: text 025-036, image 04-16, 10% blind recode, merge, R analysis, write-up, doc update.
  Early image findings: NYC Uber map shows flat +$ surge in 2022-04/05/09 and 2023-02 (earlier than the 2024 City Limits photo);
  NYC Uber receipts 2023 show "Customer payments" and "Uber service fee"; NYC Lyft receipt 2022-04 shows rider paid
  and Lyft fees; NJ/PA trips into NYC show upfront pay (geo = trip origin). Agents told to add trip_type (delivery/reservation).
- 2026-12-06 Sonnet image calibration (user request; no other work restarted): Sonnet blind-recoded img_batch_00 (40 images)
  into scratchpad sonnet_check/. Vs Opus: app/non-app 40/40; images with features 15 shared (+1 Sonnet only); status agree
  33/33 shared feature codes; platform 15/15, geo 15/15, screen 14/15. Sonnet added 10 codes, mostly post-trip duration/route on
  receipts (true, filterable by screen); one misread (rider-app "will arrive soon" as pickup_eta) and it quoted a rider first name
  (codebook says no names; file is scratchpad-only, not merged). Batch 00 is mostly 2019-22 receipts/maps; few hard cases.

---
**[COMPACTION NOTE — 2026-12-06T21:36:18Z]**  
Auto-compact triggered. Active plan: `parsed-wibbling-cray.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---

## 2026-12-06 (Sonnet session 2): coding finished, merge, analysis
- Coded: image batches 13, 15 and recode batches 02, 03 (checker OK; 12 and 14 re-checked OK). All 37 text, 17 image, 4 recode batches now complete.
- Merge: `build_reddit_display_codes.py` exit 0; 8,026 rows; 0 bad JSON; 0 dropped for enums; 5,538/5,538 candidates have a main text code; 554 recoded; image rows cover all 676 files; created_local tz America/New_York.
- Analysis: `code/analysis/reddit_display_timeline.r` runs (exit 0); 7 outputs written. Counts 1,374 rows; claim evidence 24 rows; agreement 5 rows; Opus review list 69 rows. Analysis sample after filters: 2,914 rows / 1,673 posts.
- Recode kappa (all posts, absent as a category): destination .815, upfront_total_pay .790, rate_card .790, rider_fare_after .789, surge_type .783. Among posts coded by both: rate_card .715, rider_fare_after .774, others >.93. None below 0.6.
- Positive control: AMBIGUOUS. Share-shown panel is uninformative for other_us because the pre-2022 baseline has only 2 posts. In counts, other_us became_shown posts rise only in 2022 (Uber 1 in Q1, 6 in Q3; Lyft 2 in Q3, 8 in Q4) and shown posts follow. Lyft became_shown appears in 2022-Q3, before the claimed Oct 2022 date. Needs Opus/user judgment.
- Provisional labels are rule-based only (see claim_evidence csv); U1d, U5, U6, G2 mixed; U2 contradicted (2 posts, no consistent); several silent (L1, L2a, G1a, U7). Not verdicts.
- Not done: the 10-post / 5-image spot-check from step E.

## 2026-12-07 (Opus): assessment of Sonnet session 2
- Pipeline is sound (merge checks pass, kappa .78-.82, outputs exist). Two process lapses: did not stop on the ambiguous positive control; skipped the 10-post/5-image spot-check.
- Most of the "contradicting" evidence is an artefact of the spec rules, not real contradiction:
  - U2: both contra images are 66-77 min trips, which is exactly the 45+ min long-trip flag the claim describes.
  - U1d: one contra image is an Uber Package offer whose pay is shown; trip_type was not set to delivery, so the delivery filter missed it.
  - U5: all 4 contra posts are dated 2025-11-05 (launch day, "not yet").
  - U6: both contra posts are from Apr/May 2022, mid-rollout (Phoenix was not in the pilot).
- L2a is silent partly because the rule counts only `shown` as consistent. In the window: 1 became_shown (high), 1 shown_if_gated, 1 became_hidden. L1 and G1a have no NYC5 rows at all, so they really are silent.
- 2026-12-07: drew spot-check sample (seed 20261207; 10 relevant text posts, 5 relevant image files, main coder) -> docs/reddit_display_spotcheck.csv (31 code lines, 15 items) with blank my_* columns for the user's own assessment. Script: session scratchpad draw_spotcheck.py.
- 2026-12-07: user spot-checked text items and gave image takeaways in chat; recorded in docs/reddit_display_spotcheck.csv my_* columns. I01, I02 (rate_card), I05 consistent with coder. I03: user reads a post-trip earnings screen, coder coded a reservation request card -> 4 rows marked wrong_feature (unresolved disagreement). I04 not assessed.
- 2026-12-07: user revised I03 (pre-trip estimate; pay and trip length/time shown, no destination) -> upfront and trip length correct, destination wrong_status (not_shown; coder inferred it from map pins). I04 rate_card correct (distance/time/wait breakdown). Spot-check: 23 correct, 1 wrong (I03 destination), 7 not assessed.
