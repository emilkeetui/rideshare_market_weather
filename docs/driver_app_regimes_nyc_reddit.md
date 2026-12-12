# What NYC-area Uber and Lyft drivers saw in the app, 2019–2026: evidence from Reddit

*Built 2026-12-11. Sources: r/uberdrivers and r/lyftdrivers posts and screenshots (Arctic Shift dump),
hand-coded to `docs/reddit_display_codebook.md`. Every row that counted against a claim, and every NYC
request-card or receipt screenshot, was re-checked by hand (`docs/reddit_display_review_decisions.csv`).
The verdict table is built by `code/analysis/reddit_display_timeline.r` and saved as
`output/sum/reddit_display_claims.csv` and `.tex`.*

## Summary

- **No claim in the doc is contradicted.** After review, no post counts against any of the 24 claims.
- **12 claims are supported** (at least 2 consistent posts, none against). **7 are silent** (fewer than 2
  relevant posts). **5 are descriptive** (no test rule).
- **Uber, NYC five boroughs:** the request card shows the rider rating and the pickup time and distance. It does not show
  the destination or the pay. Pay is a per-mile plus per-minute rate card, and surge is a flat dollar amount.
  This held throughout 2019–2026.
- **Lyft, NYC:**
  - Destination before accepting: not shown in Aug 2022, shown from about Nov 2022, and put behind an
    **85% acceptance rate from 1 Jul 2024**.
  - Pay: no upfront pay in NYC; pay stayed a rate card.
- **Three dates in the doc should change:**
  - Lyft upfront pay (L3) was in some US markets by **Aug 2022**, not Oct 2022.
  - Uber dropped trip direction for some Gold and Diamond drivers (U7) from **May 2024**, not Jan 2025.
  - Lyft NYC's 85% acceptance gate for trip details (L2c) starts **1 Jul 2024**, not about Oct 2024.
- **The open question G1b is answered:** NYC receipts on both apps show what the rider paid and the platform's
  fee. This is seen from Apr 2022 (Lyft) and Apr 2023 (Uber) in screenshots, and from Sep 2021 in text.

## Timeline

"Confirmed" means a screenshot shows the feature. "Reported" means a post says so in words.

### Uber, NYC five boroughs

| Date | What drivers saw | Evidence | Type |
|---|---|---|---|
| Feb 2019 | Pay on the receipt is a rate card: base + miles × rate + minutes × rate | am88ej (`am88ej_0.jpg`, Maspeth and Dyker Heights trips) | Confirmed |
| 2019–2024 | Request shows the rider rating | cmg8ii, r0frw5, 12d0m4x | Confirmed (1) / reported |
| Jan 2020 | "Uber has gotten rid of surge multipliers" | etchez | Reported |
| Mar 2022 – May 2025 | No upfront pay on the request in NYC | tm4lzm, 168mx77, 180s97v, 1g1kkll, 1kgsuve | Reported |
| Apr 2022 – Jan 2026 | Surge shown as a flat dollar amount: +$ on the map (15 screenshot posts) and as a receipt line ("Surge $1.00", "$26.00"; 3 posts) | map: uub22l and others; receipts: uj1u9p (`uj1u9p_0.png`), 135c1tg (`135c1tg_3.jpg`), 1jz8yet | Confirmed |
| Apr 2023 | Request shows the pickup time and distance ("2 min (0.3 mi) away") and the rating, and flags a long trip ("1 hr 6 min trip") but not the destination or pay | 12d0m4x (`12d0m4x_0.jpg`, Astoria) | Confirmed |
| Sep 2021 (text); Apr 2023 – Apr 2025 (screenshots) | Receipts and weekly statements show customer payments and the Uber service fee | pl7gds; 12kdl1g (`12kdl1g_1.jpg`), 135c1tg, 17z8q3r, 1fk8fe4, 1jz8yet (`1jz8yet_1.png`) | Confirmed |
| Oct 2024; Sep 2025 | Destination not shown before accepting | 1g1kkll, 1ngzmr8 | Reported |
| Aug 2025 | Rate card changed ("old rates" $1.41/mi, $0.61/min vs "new rates" $1.24/mi, $0.66/min) | 1meu2hy (`1meu2hy_0.jpg`, `1meu2hy_1.jpg`) | Confirmed |

### Uber, NYC suburbs and NJ (not NYC)

| Date | What drivers saw | Evidence | Type |
|---|---|---|---|
| Mar 2024 – Jul 2025 | **Reservations** showed the fare, route and trip length before accepting, before upfront pay arrived for ordinary requests | 1bh03rt; 1kmnf9u (`1kmnf9u_0.jpg`), 1lydvga (`1lydvga_0.jpeg`) | Confirmed |
| Dec 2023 – Nov 2024 | Direction shown only above a Pro tier or acceptance rate | 18fwr35, 1fjfglu, 1h0mfjh | Reported |
| May 2024; Sep 2024; Jan 2025 | Direction disappeared for some Gold and Diamond drivers; trip length still shown | 1cp6xmw (suburbs), 1fb6cq1 (NJ), 1hxhhou | Reported |
| 3–5 Nov 2025 on | Upfront pay on requests in the NYC suburbs. On launch day several drivers did not have it yet | 1onfiq3, 1otkkoe, 1oz5no3 (10 posts); launch-day lag: 1ooz16b, 1op3a53, 1op67t0, 1opcvik | Reported / confirmed |

### Uber, rest of the US (not NYC)

| Date | What drivers saw | Evidence | Type |
|---|---|---|---|
| Aug 2020 – May 2021 | California: request shows an estimated earnings range | ieovf1 (`ieovf1_0.jpg`), ncz4by (`ncz4by_0.jpg`) | Confirmed |
| Feb – Dec 2022 | Upfront pay rolled out; not yet in some non-pilot cities in Apr–May 2022 | st3x5d, tv4iq8, uu1wng (17 posts); not yet: u6tc7m (Phoenix), uwguc2 (Columbus) | Reported / confirmed |

### Lyft, NYC five boroughs

| Date | What drivers saw | Evidence | Type |
|---|---|---|---|
| Dec 2019 | Map shows surge across all five boroughs (whether as % or $ is not visible) | e8c3k3 | Reported |
| Apr 2022 | Receipt shows what the passenger paid ($56.41), Lyft platform fees ($26.99), and driver earnings and bonuses | u1yvil (`u1yvil_0.jpg`) | Confirmed |
| Aug 2022 | Destination not shown before accepting | wtmu5r | Reported |
| About Nov 2022 | Destination became visible before accepting ("November last year … see where the passengers were going") | 17hu81c (posted Oct 2023) | Reported, recalled |
| Jan – Feb 2023 | Receipts show a rate card (per minute and per mile); a new "Long Pickup Bonus" | 10qaxkg (`10qaxkg_0.jpg`), 110db89 (`110db89_0.jpg`) | Confirmed |
| Nov 2023 – Apr 2024 | Weekly statements show passenger payments vs driver earnings and Lyft fees | 184wgut, 18adep7, 1ch6onv | Confirmed |
| 1 Jul 2024 | Destination, distance, time and route shown only at 85% acceptance or above ("Lyft is now like Uber") | 1dtikad (`1dtikad_0.jpeg`, Lyft help screen) | Confirmed |
| Oct 2024 – Mar 2025 | Drivers below 85% report no trip details | 1fuzlgx, 1g5l5os, 1jmieq3 | Confirmed / reported |
| Aug 2025 | Receipt shows a rate card, "TLC rate adjustments", the passenger payment and the Lyft fee | 1mgck0s (`1mgck0s_0.jpeg`, Queens to Islip) | Confirmed |

### Lyft, rest of the US (not NYC)

| Date | What drivers saw | Evidence | Type |
|---|---|---|---|
| May 2021 – Apr 2022 | Prime Time % multiplier no longer shown | n8l7u8, ue74nm | Reported |
| 13–14 Aug 2022 | Upfront pay already in Metro Detroit and Southern California | wnagnt, wofkw0 | Reported |
| Nov – Dec 2022 | Upfront pay in many regions (DMV, Cincinnati, LA, …) | yjaus4, yjqyos, yjsaga (12 posts) | Reported |

## Verdicts

Counts are distinct posts. The figures in parentheses are screenshot / text posts, so a post with both is counted in both.

| Claim | Where | Claim (from the doc) | Verdict | Consistent | Against | Note |
|---|---|---|---|---|---|---|
| U1a | Uber, NYC | Request shows distance or time to pickup | supported | 3 (1/2) | 0 | |
| U1b | Uber, NYC | Request shows rider rating | supported | 4 (1/3) | 0 | |
| U1c | Uber, NYC | No destination on the request | supported | 2 (0/2) | 0 | A food-delivery offer showing the drop-off was excluded |
| U1d | Uber, NYC | No pay on the request | supported | 5 (0/5) | 0 | |
| U2 | Uber, NYC | Trip length and direction only at Gold+ with ≥85% acceptance; others see a 45+ min flag | silent | 1 (1/0) | 0 | The one screenshot shows the 45+ min flag |
| U3 | Uber, NYC | Pay is a rate card | supported | 9 (6/3) | 0 | |
| U4a | Uber, NYC | Surge shown as +$ | supported | 18 (18/0) | 0 | |
| U4b | Uber, NYC | Surge on the request card undocumented | descriptive | 0 | 0 | Still undocumented |
| U5 | Uber, NYC suburbs | Upfront pay from 5 Nov 2025 | supported | 10 (5/5) | 0 | Launch-day "not yet" posts not counted against; reservations showed fares earlier |
| U6 | Uber, other US | Upfront pay rollout Feb–Jul 2022 (positive control) | supported | 17 (0/17) | 0 | Not-yet posts before Aug 2022 not counted against; California earlier |
| U7 | Uber, suburbs and NJ | Direction dropped for some Gold/Diamond, Jan 2025 | silent | 1 (0/1) | 0 | **Two earlier reports: May and Sep 2024** |
| U8 | Uber, NYC | Reservations may show more; payouts removed Apr 2024 | descriptive | 0 | 0 | Two posts on ordinary requests moved to U1d |
| U9 | Uber, US | New Pro program outside NYC from 2026 | descriptive | 2 (0/2) | 0 | |
| L1 | Lyft, NYC | No upfront pay in NYC | silent | 0 | 0 | |
| L2a | Lyft, NYC | Destination shown about Nov 2022 – Jul 2024 | silent | 1 (0/1) | 0 | One recalled report; Aug 2022 "not shown" also matches the doc |
| L2b | Lyft, NYC | Destination preview removed Jul 2024 | silent | 1 (0/1) | 0 | The help screen (counted under L2c) supports it |
| L2c | Lyft, NYC | Trip details only at ≥85% acceptance since about Oct 2024 | supported | 3 (2/2) | 0 | **Gate starts 1 Jul 2024** (Lyft help screen) |
| L2d | Lyft, NYC | Request shows rider rating | silent | 1 (0/1) | 0 | |
| L2e | Lyft, NYC | Pickup distance or time undocumented | descriptive | 1 (0/1) | 0 | |
| L3 | Lyft, other US | Upfront pay from Oct 2022 (positive control) | supported | 12 (0/12) | 0 | **Already in Detroit and SoCal by Aug 2022** |
| L4 | Lyft, any | Prime Time % replaced by flat-$ zones, dropped about 2022 | supported | 2 (0/2) | 0 | Not NYC-specific; two vague "surge" posts dropped |
| G1a | Both, NYC | Request does not show rider fare or platform cut | silent | 0 | 0 | |
| G1b | Both, NYC | Open: does the receipt show rider fare or platform cut? | descriptive | 18 (10/13) | 0 | **Answered: yes, on both apps** |
| G2 | Both, any | Quests and bonuses announced in advance | supported | 152 (38/117) | 0 | Posts saying bonuses were not offered are about whether bonuses existed, not whether the app showed them, so they were dropped |

**Verdict rule:**
- *Supported:* at least 2 consistent posts and none against.
- *Contradicted:* at least 2 against and none consistent.
- *Mixed:* posts on both sides.
- *Silent:* fewer than 2 relevant posts.

Positive control: upfront pay outside NYC appears in posts from 2022 onward, as the national rollouts
predict. The user accepted this count evidence on 2026-12-11.

## Caveats

- **Selection.** Reddit posters choose what to post, and complaints and unusual screens are over-represented.
  Counts confirm and date features; they do not measure how many drivers saw something.
- **Missing images.** About 24% of the linked images had been deleted from Reddit. Text posts remain.
- **Thin early coverage.** 2019–21 has roughly 150–230 NYC posts a year. A silent verdict means no posts
  were found, not that the feature was absent.
- **Location.** Location is where the trip or the poster's driving is based, read from the post. Most
  non-NYC evidence (the positive controls U6 and L3) is text only.
- **Recalled dates.** Posts such as 17hu81c recall a change months later, so they date it less reliably
  than a screenshot taken at the time.
- **Coding reliability.** A blind recode of 10% of text posts gives kappa 0.78–0.82 on the key features
  (`output/sum/reddit_display_recode_agreement.csv`). Spot-check: 23 of 24 assessed code lines were
  correct (`docs/reddit_display_spotcheck.csv`).
- **Corrections.** Every row counted against a claim was checked by hand (69 rows), as were the 15 early
  posts used to date changes (`docs/reddit_display_early_post_checks.csv`). Deliveries, duplicates and
  posts about whether bonuses were offered were dropped.
