# Handoff prompt 2: finish the Reddit "what drivers see" coding (Sonnet session)

Paste everything below the line into a new Claude Code session started in `Z:\ek559\fhv_extreme_weather`, with the model set to Sonnet. Start it after the usage limit resets (7:30pm America/New_York on 2026-12-06).

---

You are finishing a task that a previous session got about 70% through before a usage limit stopped it. Read, in this order:
1. `CLAUDE.md`
2. `.claude/plans/reddit-app-display-claims-handoff-sonnet.md` (the original handoff). **It is still the authority** for the agent prompts (steps A–B), the merge checks (D), the R analysis spec (E), the wrap-up (F) and the rules that bind you. This prompt only tells you what is already done.
3. `docs/reddit_display_codebook.md` and `docs/reddit_display_claims.csv`
4. `.claude/logs/2026-12-05-reddit-display-claims.md`

Then run `git status` and `git log --oneline -3`. The branch is `reddit-driver-app-evidence`. The multiapp-overlap files are untracked on purpose; leave them alone. Do not commit unless the user asks.

## Working folder
`S = Z:/ek559/.claude-tmp/claude/z--ek559-fhv-extreme-weather/13a88827-586a-439c-b1c5-6268b094b133/scratchpad`
Coder output is in `S/display_codes/`. Do not merge `S/sonnet_check/`.

Checker (already written and tested):
```
"Z:/ek559/nys_algal_bloom/NYS algal bloom/code2/Scripts/python.exe" -I S/check_codes.py S text|img|recode NN [NN ...]
```
It prints `OK` or `FAIL` per batch (every post id or image file covered, every line valid JSON). Use `-I` and give `S` as the full path.

## State (2026-12-06)
**Done and checked (do not redo):**
- Text coding: all 37 batches, `codes_000` to `codes_036`.
- Image coding: batches 00–12, 14 and 16.
- Blind recode: `recode_00` and `recode_01`.
- Recode batch files already exist: `S/recode_batches/recode_batch_00..03.txt` (554 posts, seed 20261205). `S/recode_batches.py` made them; do not re-run it.

**Still to do:**
1. **Image batches 13 and 15.** Their files do not exist. Run the checker on 12 and 14 first as a sanity check.
2. **Recode batches 02 and 03.** Their files do not exist.
3. Merge (step D), the R analysis (step E), and wrap-up (step F) from the original handoff.

## Step 1: launch the remaining coders (up to 4 at once, `model: sonnet`)
Use the prompts in the original handoff, with the paths below.
- Image agent A: batches 13 and 15 (same image prompt as original step B; two batches, one agent, or one agent each).
- Recode agent B: batches 02 and 03. Use the original step A text prompt, but read `S/recode_batches/recode_batch_NN.txt`, write `S/display_codes/recode_NN.jsonl`, and add: "Do not look at any other codes files (this is a blind recode)."
- Replace `S` with the full path above in every prompt.
- After each agent finishes, run the checker. If a batch fails, re-code that batch once; if it fails twice, stop and ask.
- If the usage limit cuts the agents off again, report which batches are complete and stop. Do not retry in a loop.

## Steps after coding
Follow the original handoff:
- **D. Merge:** run `code/build/build_reddit_display_codes.py "<S>/display_codes"`. `clean_data/reddit_display_codes.parquet` must not exist yet; if it does, stop and ask. Check: exit 0, no bad JSON, under 2% of relevant rows dropped for invalid enums, "Candidates with no main text code" = 0, `created_local` tz America/New_York, image rows cover all 676 files.
- **E. Analysis:** write `code/analysis/reddit_display_timeline.r` and its seven outputs. **Positive control first:** `output/fig/reddit_upfront_by_geo.png` must show other_us upfront-pay posts rising in 2022. If not, stop and report before going on. If kappa on any key feature is below 0.6, report it and do not revise the codebook.
- **F. Wrap-up:** append results to `.claude/logs/2026-12-05-reddit-display-claims.md`; report output paths and row counts, the positive-control result, kappa, the provisional claim labels (marked provisional) and the size of the Opus review list.

## Do not
- Write verdict prose, `docs/driver_app_regimes_nyc_reddit.md`, or edit the Claude Doc. Those stay with an Opus session.
- Re-run `select_reddit_display_candidates.py` or `recode_batches.py`.
- Open images with a script. View them only with the Read tool.
- Tune codes or rules to make the Claude Doc look right. A contradicted claim is a result.

## Notes from the first coding pass (for the Opus review later; not for you to act on)
- Sonnet image coders coded Lyft "Passenger payments" lines on weekly/ride earnings screens as `rider_fare_after` shown, and the Uber per-trip receipt as `not_shown` (medium confidence). Uber weekly statements and some receipts do show customer fare and the Uber service fee. These are the rows most likely to move the `G1b` claim, so keep them in the Opus review list.
- Lyft map dollar bubbles and Uber "+$ included" chips are coded `surge_plus_dollar` at medium confidence, though they may be bonuses or boosts.
- Lyft "Incl. x% / $ bonus" on request cards is coded `surge_on_request` at medium confidence.
- Reservation screens are coded `request_card` with `trip_radar` shown (medium confidence).
