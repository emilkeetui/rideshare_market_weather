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

## 2026-12-11: positive control decision
- User accepted the count-based positive control as passed. Non-NYC posts that say upfront pay became shown appear only from 2022 (Uber 1 in Q1, 6 in Q3; Lyft 2 in Q3, 8 in Q4). The share figure is uninformative because the pre-2022 baseline has 2 posts.
- Caveat for the write-up: the Lyft rise starts in 2022-Q3, before the claimed Oct 2022 date. Report it; do not adjust the claim date to fit.
- Open: user questioned why non-NYC rides are needed at all. Proposed NYC-only verdicts (drop U6/L3; word NYC absence verdicts as "no NYC evidence found"). Not yet decided.
- Next: Opus re-check of the 69 items in output/sum/reddit_display_opus_review.csv.
- 2026-12-11: user chose verdicts over all locations (not NYC-only).
- 2026-12-11: Opus pre-review of the 69 review rows done: viewed all 32 screenshots, read all 51 posts. Calls in docs/reddit_display_prereview_calls.csv: agree 38, artefact_of_rule 16, not_relevant 7 (delivery/out of scope), wrong_feature 4, duplicate 3, unclear 1.
  - Every G2 "contradiction" is about bonuses not being offered (availability), not about the app not showing them. U2/U1c/U1d contras are a delivery offer (ugofj0) and the 45+ min long-trip flag (12d0m4x). U8 contras (1g1kkll, 1kgsuve) concern ordinary requests and support U1d. U5 contras are all launch-day lag. U6 contras are pre-July 2022.
  - L4 rows (abg91h, e8c3k3) say "surge" with no % vs $ info: cannot test L4.
  - New finding: Lyft help screen (1dtikad_0) dates the NYC 85% acceptance gate for trip details to 1 Jul 2024, earlier than L2c's "about Oct 2024".
  - 1meu2hy/1meu2n2 have byte-identical images (cross-post); 1runxr5/1runxuj are duplicate posts.
- Review page for the user: scratchpad reddit_review.html (built by scratchpad make_review_page.py); decisions export to docs/reddit_display_review_decisions.csv.
- 2026-12-11: user review saved to docs/reddit_display_review_decisions.csv: 69/69 decided; 68 accept my call, 1 other.
  - Row 2 (e252x5, unclear): accepted; note "appears to be NYC". Treat as unclear (geo nyc5 confirmed), not counted for U1c.
  - Row 29 (12d0m4x pickup_eta): "other"; note: card also shows trip length, pickup location and distance to pickup. pickup_eta stays shown; trip length is already row 28.
- 2026-12-11: reddit_display_timeline.r now applies the review decisions (section 0): drops 24 rows incl. 6 whole posts (deliveries, duplicates), 1 status fix (U2 long-trip flag), 5 confidence fixes. Rule changes: U5 contra counts only from 2025-11-06, U6 only from 2022-08-01; U8 excludes 1g1kkll, 1kgsuve. Review list output frozen (not overwritten).
- New outputs: output/sum/reddit_display_claims.csv/.tex (verdicts; tex compiles clean in scratchpad test), output/sum/reddit_display_change_dates.csv. Script exit 0; all 10 outputs non-empty.
- Verdicts: supported U1a U1b U1c U1d U3 U4a U5 U6 L2c L3 L4 G2; silent U2 U7 L1 L2a L2b L2d G1a; descriptive U4b U8 U9 L2e G1b. No claim has a contradicting post; 0 unreviewed contradicting rows.
- Caveats: L2a is silent because its rule counts only "shown" (17hu81c "became_shown" not counted); L4 supported on 2 posts, not NYC-specific. Change dating: new-state posts before the claimed month (U5 5, U7 5, U6 2, L3 2, L2b 1) are unreviewed.
- 2026-12-11 (user): L2a now counts became_shown as consistent. Result: 1 consistent post (17hu81c), still silent (rule needs 2).
- 2026-12-11: checked the 15 early "new state" posts from the change dating (4 screenshots viewed) -> docs/reddit_display_early_post_checks.csv.
  - U5: 3 of 5 are reservations (fare shown on reservations before Nov 2025), 1 delivery, 1 unclear. No early ordinary-request upfront pay in the suburbs.
  - U6: both are California 2020-21 cross-country requests with earnings ranges (California showed ranges before the national rollout).
  - L3: both genuine: Lyft upfront pay in Detroit and SoCal by mid-Aug 2022, before the claimed Oct 2022.
  - U7: 2 genuine earlier reports of direction disappearing for Gold/Diamond (suburbs May 2024, NJ Sep 2024); 3 are tier/acceptance gates.
  - L2b: wtmu5r is the pre-Nov-2022 'not shown' state the doc describes, not an early removal.

---
**[COMPACTION NOTE — 2026-12-12T04:02:51Z]**  
Auto-compact triggered. Active plan: `wild-bouncing-hamming-of-30f42d05-08f1-4b12-b41c-a338ba2b7b19.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---
- 2026-12-11: Claude Doc EhPNrPeNJWt5Zh6VP9LWx3 edited directly (user: "edit directly"), rev 36 -> 53.
  Timeline table: added "Reddit verdict (Dec 2026)" column; dates fixed (Uber direction drop May 2024 - Feb 2025;
  Lyft 85% gate 1 Jul 2024, row moved; Lyft upfront pay Aug-Nov 2022); 3 new rows (NYC receipts show rider fare
  and fee; Uber NYC +$ surge; suburban reservations showed fare). "Shown before accepting" table: pickup cell adds
  12d0m4x; Lyft 85% date; rider-pays row notes receipts after trip. Surge paragraph adds Apr 2022 screenshots;
  Gaps "NYC receipts" marked filled; note on the verdict rule under the timeline table. All links checked.
