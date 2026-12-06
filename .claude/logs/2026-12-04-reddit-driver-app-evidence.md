# Session: 2026-12-04 â€” Reddit driver-app evidence (Arctic Shift)

## Objective
Download NYC-related posts/comments from r/uberdrivers, r/lyftdrivers, r/rideshare (2019-01 to 2026-11)
via the Arctic Shift API, flag pay-regime terms, and save screenshots of NYC pay posts, to date
what drivers saw in the Uber/Lyft apps. Plan: `.claude/plans/reddit-driver-app-evidence-arctic-shift.md`.
Steps 0-3 by implementer; step 4 (review, write-up) by main session.

## Changes Made
- Branch `reddit-driver-app-evidence` created; multiapp-overlap files left untracked and unstaged.
- `.claude/plans/reddit-driver-app-evidence-arctic-shift.md`: copy of the approved plan.
- `.claude/hooks/protect-raw-data.py`: added `raw_data/reddit` to `EXEMPT_DIRS` (download target).

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Author fields dropped before writing | Usernames not needed |
| `.part` then rename per month | No half-written files after a crash |

## Verification Results
- [ ] Pilot run
- [ ] Full download, 95 files per subreddit, no .part
- [ ] Parquet checks
- [ ] Image manifest <= 1 GB

## Open Questions / Blockers
-

## Next Steps
-

---
**[COMPACTION NOTE — 2026-12-04T18:23:22Z]**  
Auto-compact triggered. Active plan: `vast-baking-book.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---

## Pilot problem (2026-12-04)
- First pilot: HTTP 403. urllib's default User-Agent is blocked; now sends `fhv-extreme-weather-research/1.0 (...)`.
- API returns its errors as HTTP 422 with a JSON body; script now reads the body.
- Second pilot: Jan-Mar 2021 all INCOMPLETE, 183 retries, 26 failed searches. Stopped (>10% fail rule).
- Diagnosis: 422 "Timeout. Maybe slow down a bit" returns in <1 s, while a successful text search takes 5-6 s.
  So this is a rate limiter that rejects calls up front, not slow queries. Probing spacing to size SLEEP_S.
- Pilot then crashed on "Too many requests" (also a rate-limit refusal; now retried, not treated as a bug).
  Note: my probe overlapped the pilot for part of its run; a Windows `ps` check falsely showed the pilot as stopped.
- Rate probe: `x-ratelimit-reset` header shows a 60 s window. Text searches succeed only ~2-3 per window even at
  10 s spacing. Plan's design (~45 calls per sub-month x 285 sub-months) would take ~70-100 h, so redesign needed.
- Testing whether plain listings (no text filter) are cheaper, so we can page all posts and filter locally.
- Listing probe: plain listings (no text filter) get ~7-10 calls/min through vs ~2-3 for text searches.
  Jan 2021 r/uberdrivers = 848 posts in 9 pages.
- DESIGN CHANGE (user said "address the problem"): download_reddit_driver_posts.py now pages ALL posts per
  sub-month, keeps NYC matches locally (word-boundary regex on title+selftext), then fetches thread comments
  by link_id. Comment body search dropped, so NYC comments under non-NYC posts are not collected.
  Refusals wait out `x-ratelimit-reset` (up to 6 tries). Failures log to failed_listing.csv; the old
  failed.csv (32 rows from the abandoned design) is stale, and the hook blocks deleting it.
- download_reddit_images.py written (step 3), not run yet.
- Pilot v2 (listing design): uberdrivers 2021-01 DONE, 838 listed, 20 NYC posts, 174 thread comments, 29 calls,
  but 17 refusals and 17.4 min (~36 s per successful call). Full run projects ~80 h (285 sub-months).
  Over the 4 h stop threshold: pilot stopped, no process left. Kept the complete 2021-01 files.
  Of the 29 calls, 9 were listing pages and 20 were thread fetches.

## Open Questions / Blockers
- API throughput (~1.7 calls/min effective) makes 2019-2026 x 3 subs infeasible in one sitting. Need user choice:
  bulk subreddit dumps, narrower scope, drop thread comments, or a multi-day resumable background run.
- USER SCOPE CHANGE: r/uberdrivers and r/lyftdrivers only; no thread comments. Downloader now lists posts only,
  paces call starts 8.5 s apart (MIN_INTERVAL_S; ~7 calls pass per 60 s window), skips when the posts file exists.
  Build script reads posts only. comments/uberdrivers_2021-01.jsonl is a leftover from pilot v2 and is not read.
- Pilot v3 started (uberdrivers 2021; 2021-01 already on disk, so 11 months).
- USER: also keep ANY post with an image (app screenshots, NYC or not). Same calls (filter is local).
  Downloader keeps NYC OR image; "image" = gallery/inline media_metadata or direct i.redd.it/i.imgur/.jpg-type
  link. Preview-only link posts (news thumbnails) excluded. Output moved to posts_nyc_or_image/ so the 3
  NYC-only pilot months in posts/ (2021-01..03) are not overwritten; posts/ is not read.
- Pilot v4 started (uberdrivers 2021, 12 months) to measure image posts per month.
- Pilot v4 result (uberdrivers 2021, 11 of 12 months complete): per month 1,483 listed, 14 NYC, 252 image,
  265 kept, 15 calls, 0.66 MB JSONL. Image posts = ~18x the NYC posts. Calls unchanged by the image rule.
  184 calls, 53 refusals (29%, all retried), 1 hard failure (2021-04, 0.5%; re-runs next time).
  Mean 23 s per call. Projection 17.5 h if lyftdrivers is the same size as uberdrivers. Over 4 h -> stop and ask.
- Image posts: 1.25 files per post; 7% have a pay term, ~0.4% mention NYC. Full-run estimate ~48k image posts,
  ~60k files, likely 10-30 GB at a typical screenshot size (not measured). Image posts with NYC or a pay
  term: ~3,700 posts, ~4,700 files, likely 1-2 GB.
- Build and image scripts now read posts_nyc_or_image/; preview-only thumbnails dropped from image counts in
  all three scripts (one image definition).
- USER DECISIONS: (1) run the full download (~10-15 h, background); (2) images option (a): image posts that
  mention NYC or a pay term; image cap raised 1 GB -> 2 GB. download_reddit_images.py updated.
- Full download started; log at scratchpad full_run.log.

## Handoff: remaining mechanical work (fit for a Sonnet session)
State: full download RUNNING in the background, launched from the Opus session. Do NOT start a second copy
while it runs: two copies share the rate limit and both slow down. Check first:
  PowerShell: Get-CimInstance Win32_Process -Filter "Name='python.exe'" | ? { $_.CommandLine -like '*download_reddit*' }
Log: Z:/ek559/.claude-tmp/claude/z--ek559-fhv-extreme-weather/6bf296f2-4124-4c17-8906-e85c551fa3a6/scratchpad/full_run.log
If the process died (session closed), just re-run the same command: finished months are skipped.
Steps, in order:
1. When the download ends: re-run once to fill INCOMPLETE months (see failed_listing.csv; rows stay after a fix,
   so judge completeness by files, not by that CSV).
2. Check: posts_nyc_or_image/ has 95 .jsonl per sub (uberdrivers, lyftdrivers) = 190, no .part files.
   Ignore posts/, comments/ and failed.csv (superseded pilots; hook blocks deleting them).
3. Run build_reddit_pay_evidence.py. Check: item_id unique; created_local tz America/New_York, no NaN;
   dates 2019-01..2026-11; uber_flag and lyft_flag both have hits.
4. Run download_reddit_images.py (selection = image AND (NYC OR pay term), cap 2 GB). Check manifest total
   bytes <= 2 GB; report saved/failed counts. Never open images with a script. Do not view them: step 4 is Opus.
5. Append results here and report output paths and row counts. Do not commit unless asked.
Stop and ask if: more than ~10% of months stay INCOMPLETE after the re-run; any ParamError / HTTP 403;
i.redd.it or i.imgur.com refuse most image downloads (e.g. 403/429 on most); the image selection is far
off the ~3,700-post estimate (say <1,000 or >10,000).

## Results 2026-12-05
- Full download DONE (~13 h): 190/190 month files in posts_nyc_or_image/ (95 per sub), no .part, 0 incomplete,
  391 MB. Final run: 2,817 calls, 614 refusals (all retried), 0 hard failures.
  Per sub-month mean: 1,522 listed, 16 NYC, 543 image, 556 kept (image share grew over time: 252/mo in 2021).
- build_reddit_pay_evidence.py: clean_data/reddit_nyc_driver_posts.parquet, 102,569 rows (uberdrivers 72,780,
  lyftdrivers 29,789), all kind=post. item_id unique; created_local tz America/New_York, 0 NaN; range
  2018-12-31 19:58 EST (= 2019-01-01 UTC) to 2026-11-30. uber_flag 25,130, lyft_flag 10,837, nyc_flag 3,101,
  pay_flag 8,052. output/sum/reddit_pay_terms_by_month.csv: 259 rows, 2019-01..2026-11.
- Image selection (image AND (NYC OR pay)): 8,399 posts, 13,333 files (uber 5,954 / lyft 2,445 posts).
  2.3x the ~3,700-post estimate (image share rose after 2021; pay_flag is broad: surge, streak, per mile).
  Under the 10,000 stop line, but file sizes unknown, and the 2 GB cap would cut off chronologically
  (selection order is parquet order: uberdrivers by month first), biasing coverage. NOT run; asked the user.
- Assessment (Opus, 2026-12-05). Image size sample: 200 random URLs from the selection (HEAD, seed 20261205):
  75.5% alive (49 x 404, deleted on Reddit), mean 402 KB, median 178 KB (i.redd.it 742 KB, preview.redd.it
  188 KB). 13,284 URLs -> est. ~4 GB (range ~3-5.5 GB), ~6 h at 1 s/download. The 2 GB cap would stop mid-2023
  for uberdrivers and never reach lyftdrivers. Posts do NOT need re-downloading: JSONL keeps url,
  media_metadata, gallery_data. Bugs found: monthly CSV drops 42% of NYC posts (no "uber"/"lyft" word);
  image script retries 404s; gallery index not in gallery_data order. Plan copy is out of date.
- 2026-12-05 (user-approved): image script fix 2 (final 4xx not retried; skipped on re-run via manifest) and
  fix 3 (gallery display order from gallery_data.items; 1,294 of 2,019 sampled galleries had been out of order,
  URL sets unchanged). Cap raised to 6 GB. Plan copy rewritten to the as-built design.
  Bug 1 (monthly CSV platform attribution) explained, not changed: no re-download needed, only a build re-run.
- 2026-12-05: bug 1 fixed (user-approved): NYC posts naming neither "uber" nor "lyft" take their subreddit's
  platform in output/sum/reddit_pay_terms_by_month.csv. Build re-run; parquet content unchanged (102,569 rows).

## Handoff v2 (supersedes the handoff above): image download, step 3 (Sonnet window)
Steps 1-2 are DONE; do not re-run the post download or the build. Read
.claude/plans/reddit-driver-app-evidence-arctic-shift.md (step 3, Stop and ask, Verification) first.
1. Confirm no download_reddit_* python process is running (see command in handoff v1).
2. Run in the background: python.exe -u code/build/download_reddit_images.py > <scratchpad>/images.log 2>&1
   Expected: 8,399 posts, 13,284 URLs, ~75% HTTP 200, ~25% 404, ~4 GB, ~6 h. Cap 6 GB. Resume-safe.
3. Verify per the plan; never open or view images (viewing is step 4, Opus). Append results here. No commit.

---
**[COMPACTION NOTE — 2026-12-05T20:45:40Z]**  
Auto-compact triggered. Active plan: `vast-baking-book.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---

---
**[COMPACTION NOTE — 2026-12-05T21:21:22Z]**  
Auto-compact triggered. Active plan: `vast-baking-book.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---

## Step 3 result (2026-12-06, Sonnet window): image download DONE
- Ran download_reddit_images.py to completion, exit 0. Output: raw_data/reddit/images/ + manifest.csv.
- Manifest: 13,284 rows (one per attempted image, all post_id/k unique), covering 8,389 posts
  (8,399 selected; 10 selected posts produced no image URL).
- Status: 10,059 HTTP 200 (75.7%), 3,225 HTTP 404 (24.3%), 0 other statuses -> no stop-and-ask trigger.
- Size: 2,964.5 MB saved (2.76 GiB on disk), under the 6 GB cap (cap did not bind; below the ~4 GB estimate).
- Check: files on disk (10,059) == manifest 200-rows; no 200-row lacks a file.
- Images NOT viewed (step 4, Opus). Nothing committed.
