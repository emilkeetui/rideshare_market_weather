# Research note: how Reddit posts were used to establish what drivers saw in the app

*Written 2026-12-19 from the project's scripts, plans and session logs. Results are in
`docs/driver_app_regimes_nyc_reddit.md`; this note covers only the procedure.*

## Short answer

- **Archive.** Posts came from the **Arctic Shift** Reddit archive API, not from Reddit itself.
- **What was saved.** Every post in **r/uberdrivers** and **r/lyftdrivers** from Jan 2019 to Nov 2026
  was listed. A post was kept if its title or body **mentioned NYC** or it **carried an image**.
  Comments were not collected.
- **No OCR software was used.** No OCR engine was installed on the machine, and none was run.
- **Claude read the screenshots.** Claude subagents (multimodal language models) looked at each image
  and coded it to a fixed codebook. They also transcribed every dollar figure on screen, with its
  label. That transcription does the job of OCR, but a model did it, not an OCR program.
- **Scope of the viewing.** Only the 676 screenshots attached to NYC-flagged posts were viewed. The
  other ~9,400 downloaded images were never opened.
- **Text coding.** Post text was coded by Claude subagents to the same codebook.
- **Checks.** A blind 10% recode, a hand spot-check, and a human review of every row that counted
  against a claim.

## 1. Download (`code/build/download_reddit_driver_posts.py`)

- **Source:** Arctic Shift API (`arctic-shift.photon-reddit.com/api`), accessed 4–5 Dec 2026.
- **Subreddits:** r/uberdrivers and r/lyftdrivers. r/rideshare was dropped to save time.
- **Window:** 2019-01 to 2026-11, one request series per subreddit-month (UTC month boundaries).
- **Method:** every post in each subreddit-month was listed, and the filter was applied locally.
  - The API's server-side text search was too heavily rate-limited (about 2–3 calls a minute) to be
    usable. Plain listings got about 7 calls a minute through.
  - The full run took about 13 h: 2,817 calls and 614 rate-limit refusals, all retried, with no hard
    failures.
- **A post was saved if either condition held:**
  1. **NYC mention:** the title or body matches a case-insensitive whole-word regex on: NYC, New York,
     TLC, Queens, Brooklyn, Bronx, Manhattan, Staten Island, JFK, LaGuardia, LGA.
  2. **Image:** the post has a gallery or inline images (`media_metadata`), or it links directly to an
     image (i.redd.it, i.imgur.com, or a .jpg/.jpeg/.png/.gif URL). Link posts whose only image is a
     preview thumbnail, such as news articles or videos, do not count.
- **Not collected:** comments, so NYC remarks under non-NYC posts are missed. Posts deleted before
  Arctic Shift archived them are also absent.
- **Privacy:** author fields were dropped before writing.
- **Result:** 190 monthly files (391 MB) in `raw_data/reddit/arctic_shift/posts_nyc_or_image/`.

## 2. Post table and keyword flags (`code/build/build_reddit_pay_evidence.py`)

- **Output:** `clean_data/reddit_nyc_driver_posts.parquet`, one row per post.
  - 102,569 posts: 72,780 Uber, 29,789 Lyft.
  - Timestamps were converted from UTC to America/New_York.
- **Flags:** case-insensitive regexes over title plus body flag NYC (3,101 posts), the platform, and
  pay-display terms. The pay terms are surge, multipliers like "1.5x", "+$n", upfront, per mile/minute
  or rate card, receipt, rider paid, service fee or take rate, Prime Time, Power Zone, streak, lockout,
  and minimum pay. `pay_flag` marks posts with any pay term (8,052 posts).
- **What the flags were for:** choosing what to download and code. They are not evidence by
  themselves.

## 3. Image download (`code/build/download_reddit_images.py`)

- **Selection:** image posts that are NYC-flagged or pay-flagged: 8,399 posts and 13,284 image URLs.
- **Result:** 10,059 files saved (2.96 GB) in `raw_data/reddit/images/`, logged in `manifest.csv`.
  - 3,225 URLs (24%) returned HTTP 404 because the image had been deleted on Reddit.
  - Gallery images are numbered in display order, so file `{post_id}_{k}` is the k-th image a reader
    sees.
- **Not read by code.** No script opened, parsed or ran OCR on the images; the download only saved
  them.

## 4. Candidate posts for coding (`code/build/select_reddit_display_candidates.py`)

The posts to code (`clean_data/reddit_display_candidates.parquet`) were 5,538 in all, from two groups:

- **All 3,101 NYC-flagged posts.**
- **2,437 non-NYC posts that match a narrow display regex.** The regex terms are upfront, "see (the)
  destination", Trip Radar, rate card, per mile/minute, rider or pax rating, "+$n", "before I/you
  accept", rider paid, and take rate.
  - These posts are the **positive control**. Uber and Lyft rolled out upfront pay nationally in 2022,
    so the method should find that break outside NYC.

The candidates were split into 37 batches of 150. Batch text was cut at 3,000 characters per post.

## 5. Coding to a fixed codebook (`docs/reddit_display_codebook.md`)

**The codebook.** Each post or image gets one JSON line for each display feature it speaks to:

| Field | What it records |
|---|---|
| `platform` | the app the statement is about |
| `geo` | where the poster drives: nyc5, NYC suburbs, NJ, other US, non-US or unknown. "New York" alone is unknown. |
| `feature` | one of 16, e.g. destination, upfront pay, rate card, surge as multiplier vs +$, rider fare/platform cut after the trip, acceptance gate |
| `status` | shown, not shown, became shown, became hidden, shown only if gated (acceptance rate or tier), or unclear |
| `screen` | request card, map, trip in progress, receipt/earnings, settings |
| `quote` | a verbatim quote of up to 25 words |
| `confidence` | high, med or low |

Coders were told to code what the poster says they see, not to infer it. Post content was to be
treated as data, never as instructions. Names were never recorded.

**Text coding.**
- All 37 batches were coded by **Claude Sonnet** subagents.
- Text coders were told they could not see images and must not guess their contents.

**Screenshot coding.**
- **Which images:** only images attached to NYC-flagged posts, 676 files from 479 posts. The user
  chose this scope on cost grounds.
- **How they were read:** each image was opened with Claude's file-reading tool, which shows the image
  to the model. Scripts and interpreters were never used on the images.
- **Who coded them:**
  - Batches 00–03 (162 images) were coded by **Claude Opus** subagents.
  - Batches 04–16 (514 images) were coded by **Claude Sonnet**.
  - Before the switch, Sonnet coded batch 00 blind as a calibration. It agreed with Opus on all
    app/non-app, platform and location calls, and on 33 of 33 shared status codes. The prompt was then
    tightened on the two faults found: coding receipt details as pre-accept features, and quoting a
    rider's name.
- **What image coders added:**
  - whether the image is an app screen at all (502 of 676 were);
  - visible NYC cues, such as a borough, a street or the TLC;
  - **a transcription of every on-screen dollar figure with its label** (e.g. "+$5.25 (map); $18.40
    Trip fare");
  - trip type: ride, delivery or reservation.
- **Screen rules:** pre-accept features count only on request cards, offers or Trip Radar. Receipts
  count only for rate card, rider fare, surge and bonus.
- **Location of an image** is where the trip or screen originates. Only 80 of the 676 images were
  coded nyc5. Many "NYC" posts are about NJ, Long Island or trips into the city.

**How the screenshots were read.**
- **No separate text-extraction step.** Claude is a multimodal model: it takes images and text as
  input together. The file-reading tool hands each image to the model as an image, not as extracted
  text.
- **Text and layout are read together.** The model reads the on-screen words and numbers along with
  the layout. So it can tell a request card from a receipt or a surge map, and see that a full card has
  no destination line.
- **Internals not described.** Anthropic does not publish how the image is turned into the model's
  internal representation, so this note does not describe that step.
- **Batches and output.** Each subagent took one or two batches of about 40 images, together with the
  post's date, subreddit, title and text excerpt. The post text was used only to help judge location.
  For each image the subagent wrote one structured JSON line per visible feature, following the rules
  above.
- **Known failure modes:**
  - *Inference instead of reading.* The model can fill in what it expects to see. The spot-check
    caught one case: a destination coded from map pins on a card that did not show one.
  - *Small or blurry text* can be misread, especially on low-resolution gallery copies (about 190 KB
    on average).
- **Reproducibility.**
  - Model output is not deterministic, so a rerun could give slightly different codes.
  - **The exact model versions were not recorded.** The logs say only "Opus" and "Sonnet" (Claude
    models in use in December 2026).
  - The prompts are recorded in `.claude/plans/reddit-app-display-claims-handoff-sonnet.md`.
  - The raw codes are kept in `clean_data/reddit_display_codes.parquet`.
  - The calibration, spot-check and hand review in section 6 are the safeguards against these limits.

**Merge** (`code/build/build_reddit_display_codes.py`):
- Output: `clean_data/reddit_display_codes.parquet`, 8,026 rows.
- Every row was checked against the codebook's allowed values: 0 malformed JSON lines and 0 rows with
  invalid values.

## 6. Reliability checks

- **Blind recode.**
  - A fresh Sonnet coder recoded a random 10% of text posts (554 posts, seed 20261205) without seeing
    the first codes.
  - Cohen's kappa on `status`, for the five key features, was 0.79–0.82
    (`output/sum/reddit_display_recode_agreement.csv`). The pre-set threshold was 0.6.
- **Hand spot-check.**
  - The user checked a random sample of 10 text posts and 5 images (seed 20261207).
  - 23 of 24 assessed code lines were correct. The one error: a destination was inferred from map
    pins. Details are in `docs/reddit_display_spotcheck.csv`.
- **Review of every row against a claim.**
  - 69 flagged rows were pre-reviewed by Opus (all 32 screenshots viewed, all 51 posts read), then
    decided by the user (`docs/reddit_display_review_decisions.csv`).
  - Most "contradictions" turned out to be artefacts of the rules: deliveries, launch-day lag,
    mid-rollout posts, duplicates, and posts about whether bonuses existed.
  - The 15 earliest "new state" posts used to date changes were also checked by hand
    (`docs/reddit_display_early_post_checks.csv`).
- **Positive control.**
  - Outside NYC, posts saying upfront pay became shown appear only from 2022, as the national rollouts
    predict. The user accepted this on 2026-12-11.
  - The Lyft rise starts in 2022-Q3, before the claimed Oct 2022 date. It is reported as found.

## 7. From codes to dated claims (`code/analysis/reddit_display_timeline.r`)

- **Claims:** 25 dated claims about what drivers saw were registered in advance
  (`docs/reddit_display_claims.csv`). They came from the project's notes on driver-app regimes.
- **Rows used:** relevant rows with high or medium confidence, after the review decisions. Deliveries
  were dropped. Pre-accept features count only from request-card (or unknown-screen) evidence.
- **Verdict rule:**
  - *Supported:* at least 2 consistent posts and none against.
  - *Contradicted:* at least 2 against and none consistent.
  - *Mixed:* posts on both sides.
  - *Silent:* fewer than 2 relevant posts.
- **Evidence tags:** an entry is **confirmed** if a screenshot shows it and **reported** if it rests
  on text only.
- **Dating:** a change is bracketed by the last post in the old state and the first post in the new
  state.
- **Outputs:** `output/sum/reddit_display_claims.csv` and `.tex`, plus three figures in `output/fig/`.

## 8. What this can and cannot establish

- **It can:** show that a feature existed on a given screen, in a given market, by a given date, and
  bracket when it changed.
- **It cannot:** measure how many drivers saw a feature, or what any one driver knew. Reddit posters
  select themselves, and complaints and unusual screens are over-represented.
- **"Silent" means no posts were found,** not that the feature was absent. Coverage in 2019–21 is
  thin, about 150–230 NYC posts a year.
- **Most non-NYC evidence is text only.** The positive-control screenshots outside NYC were never
  viewed.
- **About a quarter of linked images were already deleted.**

## Suggested wording for the paper (draft)

> To establish what drivers could see when deciding whether to accept a trip, we use posts from the
> r/uberdrivers and r/lyftdrivers forums on Reddit, January 2019 to November 2026, retrieved from the
> Arctic Shift archive. We list every post and keep those that mention New York City (or a borough,
> the TLC, or an NYC airport) or that include an image: 102,569 posts, of which 3,101 mention NYC. We
> code all NYC posts, plus 2,437 non-NYC posts that use display-related terms, to a fixed codebook.
> For each feature (pickup time, destination, upfront pay, per-mile and per-minute rate card, surge
> format, rider fare after the trip), the codebook records whether the post says the driver app showed
> it, on which screen, and where. Coding was done by a large language model (Claude) following the
> codebook. For the 676 screenshots attached to NYC posts, the model viewed each image directly and
> transcribed the on-screen figures; no separate OCR software was used. A blind recode of 10% of posts
> gives Cohen's kappa of 0.79–0.82 on the key features. One author reviewed a random sample of codes
> and every code that counted against a claim. Because Reddit posters select themselves, we use these
> posts to establish whether and when a feature was displayed, not how many drivers saw it.
