# Session: 2026-12-05 — Driver pay, guarantees and costs: source summary

## Objective
Summarize every source gathered so far on NYC ride-share drivers 2019–2026 (income, transparency of the
company take, guarantees, surge pass-through, tips, costs, outside options), Uber vs Lyft, for a paper section.

## Changes Made
- No project code or data changed. Output is a Claude Doc:
  "NYC rideshare drivers 2019–2026: pay, guarantees, and costs — source summary"
  https://claude.ai/artifact/EhPNrPeNJWt5Zh6VP9LWx3
- Drew on: Claude Docs "NYC Rideshare Driver Pay Rules, 2019–2026" (FAorepJP4hJkeYKxM9qVSR) and
  "Rideshare Storm Policies in NYC, 2019–2026" (3dXZvQ7va2S2acd1v9RyEg); logs 2026-09-30-driver-pay-institutions,
  2026-12-03-driver-pay-floor-test, 2026-12-04-tlc-multiapp-overlap, 2026-12-04-reddit-driver-app-evidence;
  memory tlc-minimum-pay-2021; output/sum/summary_stats_trip.csv; output/sum/uber_lyft_vehicle_overlap_2019_2026.tex.

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| No new web research | User asked for sources gathered so far; gaps listed instead |
| Memory-only surge sources flagged "URL not recorded" | Not verifiable from project files |
| Tip size from Ida-window trip stats (mean $0.93 vs fare $22.92; median 0) | Already computed; no new scan |

## Open Questions / Next Steps
- Build/review the Arctic Shift Reddit download (187/190 month files on disk) for in-app pay display.
- Re-find URLs for Garg & Nazerzadeh, Uber "Upcoming changes to the Driver app", Lyft upfront-pay page, City Limits 2024-08-05.
- Read the TLC 2025 rule's 2024 driver expense study for itemized costs.

## Round 2 (same day): fill gaps — user said "fill in the parts that are missing"
- Reddit: download complete (190/190 month files); parquet already rebuilt 14:22 after last file. Read NYC post text
  (3,101 NYC-flag posts). Key dated reports: Uber NYC rate card/no upfront through May 2025; Uber NYC suburbs upfront
  from 2025-11-05; Lyft NYC upfront pay unavailable (App Store listing); Lyft NYC trip details removed ~Jul 2024 (Reddit only).
- Tips by platform computed (duckdb, column-pushed, ~1 min): Sep 2021 tipped share Uber 16.9% / Lyft 20.0%; Ida night 21.3% / 24.4%.
- Costs: TLC expense study (Parrott Dec 2024, Exhibit 13) itemized; adopted $0.850/mi (Apr 2025 supplement). PDFs text-extracted
  locally with pdftotext (WebFetch could not read them).
- Tolls: TLC round-trip toll rule (adopted 2023-10-18; Verrazzano added); congestion $2.75 (NYS) + $1.50 MTA from 2025-01-05, rider pays.
- Deactivation: Local Law 52 of 2026 enjoined 2026-07-21 (Woods); appeal unconfirmed (10-Q fetch failed; curl blocked — do not put
  the user's email in request headers).
- Unverified/unread: NPR 2022 taxi article (timeout), New School 2018 release (429, claim removed), Bloomberg lockout article, BI Ida Lyft piece.
- Doc updated in place: https://claude.ai/artifact/EhPNrPeNJWt5Zh6VP9LWx3 (rev 33).

## Round 3 (same day): new section "What drivers see before accepting a ride"
- User asked for pre-acceptance information (pickup, drop-off, pay, rider details) by firm and over time; mid-turn asked to confirm NYC status.
- NYC status: no upfront pay in the five boroughs on either app (latest evidence Nov 2026). Uber NYC request = rider rating + pickup distance;
  length/direction only Gold+ at >=85% acceptance; destination after accept; pay after trip. Lyft NYC destination preview ~Nov 2022 to ~Jul 2024,
  then only at >=85% acceptance (Oct 2024). Uber NYC suburbs upfront from 2025-11-05. Uber Pro terms (mod. 2026-11-19): new Feb 2026 program
  "All US markets except New York City".
- Sources: Reddit NYC posts (clean_data/reddit_nyc_driver_posts.parquet, read-only query), Uber newsroom 2018/2022, Uber CA blog 2021, Reuters
  Feb 2022, Engadget Jul 2022, Lyft blog Oct 2022, Garg & Nazerzadeh fn 7. Citizen Daily Post article: 403 to fetcher; browser-UA curl denied by
  permission check — not read.
- Doc rev 35 (section inserted before "What drivers know about the company's take").

---
**[COMPACTION NOTE � 2026-12-06T01:30:19Z]**  
Auto-compact triggered. Active plan: `vast-baking-book.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---
