# Session: 2026-12-19 — Research note on the Reddit evidence procedure

## Objective
Explain, for the paper's methods section, how the Reddit posts were collected (save conditions) and
analysed, including whether OCR was used.

## Changes Made
- docs/reddit_evidence_procedure.md: new note, built from the download/build/select/merge scripts, the
  codebook, the two Reddit plans and the 2026-12-04 and 2026-12-05 session logs. Ends with draft paper text.

## Key facts established
- No OCR software. Claude subagents viewed the 676 NYC-post screenshots and transcribed the on-screen $ figures.
- Image batches 00-03 (162 files) were coded by Opus and 04-16 (514) by Sonnet; all text was coded by Sonnet.
- Counts were checked against clean_data/reddit_display_codes.parquet: 8,026 rows; 676 image files, 502 of them app screens; 80 coded nyc5.

- Added the subsection "How the screenshots were read" to the note at the user's request. It covers multimodal input, the absence of a separate OCR step, failure modes, and the fact that exact model versions were not recorded.

## Open Questions / Blockers
- Not committed.
