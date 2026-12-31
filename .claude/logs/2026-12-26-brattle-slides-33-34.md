# Session: 2026-12-26 â€” Brattle talk slides 33-34 (work done in mining_wq)

## Objective
Recast slide 34 of the Brattle talk as an IV application using Brattle competition cases; add a
Google example to slide 33. No files in this project were changed except this log.

## Changes Made
- `mining_wq/writeup/.../brattle_job_talk.tex`, commit `d7532b9`, pushed to `brattle-slides-17-26`:
  - Slide 34: "Application: price effects in competition cases" (Air Canada/United, CHI Franciscan).
    SEC version kept as comments.
  - Slide 33: Google bullet (possible suit over the $500mn compliance settlement; evidence not preserved).
  - Appendix: "An instrument for route competition", linked from slide 34.
- Detailed log: `mining_wq/.claude/logs/2026-12-22-brattle-application-slides.md`

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| "About 8 times smaller", with both pairs of numbers shown | 2SLS/OLS is 7.2 (nitrate) and 9.0 (arsenic) |
| "Smaller than IV", not "than the true effect" | Gap also reflects reverse causality and LATE |
| Instrument: past national merger x pre-merger route overlap | Same logic as Acid Rain Program x sulfur; our proposal, not Brattle's stated method |
| Google suit worded as "possible" | No follow-on suit found; not a Brattle case |

## Verification Results
- [x] Deck compiles, no new overfull boxes; slides 33, 34 and the backup slide viewed
- [x] Local and remote branch both at `d7532b9`

## Open Questions / Blockers
- The Google ad tech opinion (E.D. Va., April 2025) documents deleted chats and is a Brattle case;
  could replace the news article as support for slide 33.

## Merge (user approved)
- `master` had no deck edits missing from the branch; four conflicts kept the branch version.
- Merge commit `746bd21` pushed to GitHub `master` (content identical to the branch).
- Overleaf: only `brattle_job_talk.tex` sent, after confirming no new Overleaf edits.

## Next Steps
- User compiles the talk on Overleaf and reviews slides 33, 34 and the backup slide.

---
**[COMPACTION NOTE — 2026-12-31T00:36:48Z]**  
Auto-compact triggered. Active plan: `brattle-slides-7-21-22-and-case-notes.md`.  
Resume by reading CLAUDE.md + most recent plan + `git log --oneline -5`.
---
