# Is the storm premium additive or multiplicative? How the test works

Code: `code/build/build_pay_floor_cells.py` (normal-price prediction, cells) and
`code/analysis/driver_pay_floor_surge.r` (regressions, Wald tests).
Outputs: `output/reg/driver_pay_floor_surge_2021.tex`, `output/sum/pay_floor_wald_2021.csv`.

Note: this is **not** the `SurgeProxy` on slide 7 of `docs/paper_outline_slides (1).pdf`
(zone-hour fare per mile / zone baseline fare per mile). That ratio is not built anywhere in
the code; see section 6 for why it cannot answer this question.

## 1. The question

In heavy rain a trip costs more than normal. What shape does that extra charge take, for the
rider's fare and, separately, for the driver's pay?

- **Additive:** a flat dollar amount on every trip. A $10 trip and a $40 trip both go up by about $5.
- **Multiplicative:** the normal price is scaled. With a 1.3x surge, the $10 trip goes up $3 and the $40 trip goes up $12.

The two rules differ in how the premium changes with the trip's normal price. The test
measures that relationship.

## 2. The picture: premium against normal price

For every trip in a heavy-rain hour, compute:

- **Normal price (`fare_hat`)**: what the trip would cost in dry weather.
- **Premium (`resid`)**: actual price minus normal price.

Plot premium (y) against normal price (x).

**Additive surge (+$5 per trip):**

| Normal price | Actual price | Premium |
|---|---|---|
| $10 | $15 | $5 |
| $20 | $25 | $5 |
| $40 | $45 | $5 |

This gives a flat line at $5.

**Multiplicative surge (x1.3):**

| Normal price | Actual price | Premium |
|---|---|---|
| $10 | $13 | $3 |
| $20 | $26 | $6 |
| $40 | $52 | $12 |

This gives a line through zero that rises 30 cents per $1 of normal price.

## 3. Fit a straight line

    premium = gamma + delta x normal price

- **gamma (intercept)**: the flat-dollar part.
- **delta (slope)**: the extra premium per additional $1 of normal price.

| Rule | gamma | delta |
|---|---|---|
| Pure additive, $A add-on | A | 0 |
| Pure multiplicative, m x surge | 0 | m - 1 |
| Mixed (multiplier plus flat fee, or a binding pay floor) | nonzero | nonzero |

The test fits this line, then checks whether the slope is zero (additive) or the intercept is
zero (multiplicative).

## 4. How the code implements it

### Step 1: predict each trip's normal price (Python)

For each platform, on dry hours only (no rain in the current hour or the previous 6 hours;
Henri dates and the Ida window excluded; 2% sample of floor-eligible trips):

    fare = b_mi * miles + b_min * minutes + gamma_hour-of-week     (168 hour-of-week dummies)

The same model is fit for `driver_pay`. Every trip, storm trips included, gets `fare_hat` /
`pay_hat`, and residuals in dollars: `resid_fare = fare - fare_hat`, `resid_pay = driver_pay - pay_hat`.

### Step 2: regress the premium on the normal price, by rain state (R)

Uber and Lyft are estimated separately; Via is descriptive only:

    resid = beta * fare_hat + sum_s [ gamma_s + delta_s * fare_hat ] * 1{state = s}
            + zone FE + month FE + dow FE

- `1{state = s}` is an on/off switch: 1 if the trip was in rain state s, else 0.
- `gamma_s + delta_s * fare_hat` is the line from section 3, with its own intercept and slope
  for each heavy-rain state.
- `beta * fare_hat` is the line for dry trips (the reference). Ideally beta is about 0, since the
  model was fit on dry trips. It is included to absorb any systematic misfit of the prediction
  model, so that gamma_s and delta_s measure only what rain adds.
- The fixed effects remove level differences across zones, months and weekdays, so rain trips are
  compared with dry trips from the same zone, month and weekday.

Rain states, all relative to dry (mutually exclusive):
- `cur_heavy`: current hour >= 25 mm
- `r6_heavy`: previous 6 h >= 50 mm
- `both_heavy`: both of the above
- `dry`: both below 0.1 mm
- `other`: everything else

Wald tests per heavy state: **H0: delta_s = 0** (purely additive) and **H0: gamma_s = 0**
(purely multiplicative).

### Identification and estimation details

- delta_s is identified by comparing short and long trips in the same rain state, zone, month and weekday.
- Cells are split into 20 ventile bins of predicted pay, so `fare_hat` varies within a
  zone-date-state. The regressor is the bin-cell mean (a grouping estimator).
- Weights: trips. SEs: two-way clustered by pickup zone and pickup date.
- Not a DiD: there is no event time and no reference period.

## 5. Worked example

Suppose Uber fares in `both_heavy` give gamma = 1.00, delta = 0.25. The rain premium is then:

- $10 trip: 1.00 + 0.25 x 10 = **$3.50**
- $40 trip: 1.00 + 0.25 x 40 = **$11.00**

The surge is mainly multiplicative (about 1.25x), with a small flat component of about $1.
"delta = 0" is rejected; "gamma = 0" may not be.

If instead gamma = 4.00 and delta = 0.01, every trip pays about $4 extra whatever its size, so
the surge is additive.

## 6. Why the slide-7 ratio cannot answer this

`SurgeProxy` = price / normal price gives one number per zone-hour and assumes the
multiplicative shape before looking at the data. Under additive surge it would be 1.5 for a
$10 trip and 1.125 for a $40 trip. That pattern looks like noise across zones, not evidence
of additive pricing. Other differences:

- It normalises by miles only. Storm trips are slower, so fare per mile rises without any surge.
- "Mean fare per mile" is ambiguous: the mean of trip ratios differs a lot from total fare /
  total miles, because short trips have extreme per-mile fares.
- Its baseline is zone-specific. The code's baseline is platform x hour-of-week, with zone
  entering only as a fixed effect in step 2.

## 7. Caveats when reading results

1. **gamma_s is the premium at a normal price of $0.** `fare_hat` is not centred, so gamma_s is
   an extrapolation. For a typical trip, evaluate gamma_s + delta_s x median `fare_hat`.
2. **Storm minutes count as part of "normal."** Slower storm trips already raise `fare_hat`, so
   the premium is over what the dry model charges for that duration, not for the same route on
   a dry day. This understates the total storm price effect if congestion is counted as part of the storm.
3. **Pay and fare can follow different rules** (for example multiplicative fares, additive pay),
   which is why they are run in parallel.
4. **The TLC pay floor can make pay look additive or compressed** for reasons unrelated to surge
   design. The `share_at_floor` and `log_pay_floor` regressions check for this.
