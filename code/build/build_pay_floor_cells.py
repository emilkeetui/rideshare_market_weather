# ============================================================
# Script: build_pay_floor_cells.py
# Purpose: Test how driver pay is set in storms. Per trip: TLC per-trip pay floor,
#          driver_pay / floor, a rain state at the origin (current hour and previous
#          6 h), and a dry-hour prediction of pay and fare (pay_hat, fare_hat, fit by
#          platform on dry hours only). Collapses to cells, a pay/floor ratio
#          histogram, and an hourly series around Ida. Does not presume which
#          mechanism (floor binds / additive driver surge / pricing choice) is true.
# Inputs: raw_data/hvfhv/fhvhv_tripdata_2021-MM.parquet (DuckDB, streamed, 12 columns)
#         clean_data/weather_zone_hour.parquet (precip_mm; read only)
#         clean_data/rain6h_zone_hour_2021.parquet (rain6h_mm, hours t-6..t-1; read only)
#         clean_data/ida_event_windows.json (windows.during; read only)
# Outputs: clean_data/pay_floor_cells_2021.parquet
#          output/sum/pay_floor_filter_attrition_2021.csv
#          output/sum/pay_floor_dry_model_coefs_2021.csv
#          output/sum/pay_floor_ratio_hist_2021.csv
#          output/sum/pay_floor_hourly_2021.csv
# CLI: --months 07,08,09 (default)   --force (overwrite existing outputs)
# Timezones: TLC timestamps are naive local wall clock (America/New_York). Weather
#          lookups (tz-aware America/New_York) are converted to naive wall clock by
#          DROPPING the tz label, not converting to UTC, as in build_od_weather_cells.py.
#          Jul-Sep has no DST transition. The Ida window from the JSON is also
#          reduced to naive wall clock (EDT, UTC-4). Hourly output datetime_hour is
#          written as an ISO string with offset.
# TLC pay floor (Rule 59B-24, adopted 2018-12-04, in force 2019-02-01):
#          floor = (0.631 * miles + 0.287 * minutes) / U  (non-WAV, in-city, unshared)
#          U = 0.58 for the first 12 months; CPI-adjusted +1.46% Feb 2020, no further
#          change until 2022-03-01 ($1.161/mi, $0.529/min). 2021 rates (DERIVED, not read
#          from a TLC notice):
#            per mile   = 0.631 / 0.58 * 1.0146 = 1.1038
#            per minute = 0.287 / 0.58 * 1.0146 = 0.5021
#          Cross-check: 1.161/1.053 = 1.1026, 0.529/1.053 = 0.5024 (within 0.1%).
#          Company-specific U may have applied in 2021; the mass point of
#          driver_pay / floor in dry hours is checked empirically below.
#          The floor is a per-trip minimum only: not a cap, no surge pass-through.
#          Sources: https://www.nyc.gov/assets/tlc/downloads/pdf/driver_income_rules_12_04_2018.pdf
#                   https://www.nyc.gov/mayors-office/news/2022/02/mayor-adams-delivers-raise-essential-gig-workers
# Missing weather: the MRMS panel has whole-city gap hours (45 in Jul-Sep 2021: precip 20, rain6h 33,
#          since rain6h needs >=5 of 6 hours). Trips in those hours are dropped (Jul 3.39%, Aug 0%, Sep 2.21%).
#          code/build/diagnose_weather_gaps.py checked them against ASOS: none falls in the Ida window or its
#          6 h tail, Elsa (8-9 Jul) or Henri; 31 are dry, 14 are wet/unknown but all below the heavy cutoffs
#          (closest: 2021-07-02 03:00, next MRMS hour peaks at 13.5 mm). Gaps: 07-02 03; 07-07 16; 07-15 13-19;
#          07-19 00-17; 09-16 15-22; 09-28 22 - 09-29 07 (local). Gate: warn at 2-5% loss per month, assert
#          above 5%; build_lookup() hard-asserts no gaps in the Ida windows.
# Pieces reused from code/build/build_od_weather_cells.py: PLATFORM_MAP, FILTER_RULES_SQL,
#          build_weather_lookup() (imported; that module has a __main__ guard).
# Author: EK  Date: 2026-12-03
# ============================================================

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_od_weather_cells import (FILTER_RULES_SQL, HVFHV_DIR, PLATFORM_MAP,  # noqa: E402
                                    build_weather_lookup)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAIN6H_PATH = PROJECT_ROOT / "clean_data" / "rain6h_zone_hour_2021.parquet"
IDA_JSON = PROJECT_ROOT / "clean_data" / "ida_event_windows.json"
CELLS_PATH = PROJECT_ROOT / "clean_data" / "pay_floor_cells_2021.parquet"
SUM_DIR = PROJECT_ROOT / "output" / "sum"
ATTRITION_PATH = SUM_DIR / "pay_floor_filter_attrition_2021.csv"
COEFS_PATH = SUM_DIR / "pay_floor_dry_model_coefs_2021.csv"
HIST_PATH = SUM_DIR / "pay_floor_ratio_hist_2021.csv"
HOURLY_PATH = SUM_DIR / "pay_floor_hourly_2021.csv"

FLOOR_PER_MILE = 0.631 / 0.58 * 1.0146     # 1.1038 $/mi, non-WAV (derivation in header)
FLOOR_PER_MINUTE = 0.287 / 0.58 * 1.0146   # 0.5021 $/min
HENRI_DATES = ("2021-08-21", "2021-08-22")  # CLAUDE.md sample cuts; excluded from dry fit
SAMPLE_SEED = 20211203
FIT_PCT = 2
CUR_HEAVY_MM, R6_HEAVY_MM, DRY_MM = 25.0, 50.0, 0.1   # bins already used in driver_share_weather_bins.r
HOURLY_LO, HOURLY_HI = "2021-08-25 00:00:00", "2021-09-09 00:00:00"  # naive local
N_HAT_BINS = 20
RATIO_LO, RATIO_HI, RATIO_W = 0.50, 3.00, 0.01
UNDERFLOW_LO, OVERFLOW_LO = 0.49, 3.00   # ratio_bin_lo labels for the two tail rows (real bins start at 0.50, end at 2.99)

READ_COLS = ["hvfhs_license_num", "pickup_datetime", "dropoff_datetime", "PULocationID",
             "DOLocationID", "trip_miles", "trip_time", "base_passenger_fare",
             "driver_pay", "access_a_ride_flag", "shared_match_flag", "wav_match_flag"]


def ida_during_naive() -> tuple[str, str]:
    """windows.during from the JSON, as naive local wall-clock strings (EDT label dropped)."""
    w = json.loads(IDA_JSON.read_text())["windows"]["during"]
    # wall clock: drop the offset label, not a UTC conversion
    lo = pd.Timestamp(w["start"]).replace(tzinfo=None)
    hi = pd.Timestamp(w["end"]).replace(tzinfo=None)
    return str(lo), str(hi)


def build_lookup(during: tuple[str, str]) -> pd.DataFrame:
    """(pu_zone_id, naive hour) -> precip_mm, rain6h_mm, Jul-Sep 2021 (+ margin).

    Hard gate: no missing weather in the Ida windows that feed the heavy-rain states.
    """
    w = build_weather_lookup()[["pu_zone_id", "hour_naive", "precip_mm"]]
    r = pd.read_parquet(RAIN6H_PATH, engine="pyarrow")
    assert str(r["datetime_hour"].dt.tz) == "America/New_York", "rain6h datetime_hour tz wrong"
    r["hour_naive"] = r["datetime_hour"].dt.tz_localize(None)  # drop label, not UTC conversion
    r = r.drop(columns="datetime_hour").rename(columns={"zone_id": "pu_zone_id"})
    r = r.groupby(["pu_zone_id", "hour_naive"], as_index=False)["rain6h_mm"].mean()
    r["pu_zone_id"] = r["pu_zone_id"].astype("int32")
    lk = w.merge(r, on=["pu_zone_id", "hour_naive"], how="left")
    lk = lk[(lk["hour_naive"] >= "2021-06-30") & (lk["hour_naive"] < "2021-10-02")].copy()
    assert not lk.duplicated(["pu_zone_id", "hour_naive"]).any()
    # Hard gate (docs: .claude/plans/weather-gap-gate-pay-floor-build.md). `during` is end-exclusive naive local wall clock.
    d_lo, d_hi = pd.Timestamp(during[0]), pd.Timestamp(during[1])
    h6 = pd.Timedelta(hours=6)
    p_win = (lk["hour_naive"] >= d_lo - h6) & (lk["hour_naive"] < d_hi)   # precip feeds current-hour and 6h rain
    r_win = (lk["hour_naive"] >= d_lo) & (lk["hour_naive"] < d_hi + h6)   # rain6h over the window and its 6 h tail
    assert not lk.loc[p_win, "precip_mm"].isna().any(), "missing precip_mm inside [Ida start-6h, end)"
    assert not lk.loc[r_win, "rain6h_mm"].isna().any(), "missing rain6h_mm inside [Ida start, end+6h)"
    print(f"Lookup rows (Jul-Sep): {len(lk):,}; rain6h NaN share {lk['rain6h_mm'].isna().mean():.3%}; "
          f"precip NaN share {lk['precip_mm'].isna().mean():.3%}")
    return lk


def prepare_month(con, mm: str, lookup: pd.DataFrame, during: tuple[str, str]):
    """Create TEMP TABLE trips for month mm (filters, floor fields, rain state). Returns attrition rows + counts."""
    year, month = 2021, int(mm)
    start = pd.Timestamp(year, month, 1)
    end = pd.Timestamp(year + (month == 12), month % 12 + 1, 1)
    src = HVFHV_DIR / f"fhvhv_tripdata_2021-{mm}.parquet"
    print(f"\n=== {mm}: {src.name} ({src.stat().st_size/1e6:.0f} MB); pickups in [{start}, {end}) naive local ===")
    con.execute(f"CREATE OR REPLACE TEMP VIEW raw AS SELECT {', '.join(READ_COLS)} FROM read_parquet('{src.as_posix()}')")

    in_month = f"(pickup_datetime >= TIMESTAMP '{start}' AND pickup_datetime < TIMESTAMP '{end}')"
    rules = FILTER_RULES_SQL + [("in_month", in_month)]
    sel = ", ".join([f"sum(CASE WHEN NOT coalesce({sql}, false) THEN 1 ELSE 0 END) AS fail_{n}" for n, sql in rules])
    all_pass = " AND ".join([f"coalesce({sql}, false)" for _, sql in rules])
    row = con.execute(f"SELECT count(*) AS n_raw, {sel}, sum(CASE WHEN {all_pass} THEN 1 ELSE 0 END) AS n_kept FROM raw").fetchdf().iloc[0]
    n_raw, n_kept = int(row["n_raw"]), int(row["n_kept"])
    attr = [{"month": mm, "rule": n, "n_dropped": int(row[f"fail_{n}"]), "n_raw": n_raw,
             "share_dropped": int(row[f"fail_{n}"]) / n_raw} for n, _ in rules]
    for r in attr:
        print(f"  drop {r['rule']:<16s} {r['n_dropped']:>10,}  ({r['share_dropped']:.4%})")
    print(f"  raw rows {n_raw:,}; filtered trips {n_kept:,}")
    assert n_kept > 5_000_000, f"filtered trips {n_kept:,} implausibly low (expect 15-25M)"

    plat_case = "CASE hvfhs_license_num " + " ".join([f"WHEN '{k}' THEN '{v}'" for k, v in PLATFORM_MAP.items()]) + " END"
    d_lo, d_hi = during
    con.register("wlookup", lookup)
    # floor_eligible: PU zone != 1 (EWR), DO zone not in {1, 264, 265}, not matched-shared, not WAV-matched.
    # Out-of-city miles/minutes are paid under other rates and cannot be split, so those trips are excluded.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE trips AS
        WITH t AS (
          SELECT {plat_case} AS platform, PULocationID::INTEGER AS pu_zone_id,
                 pickup_datetime AS pu_ts, date_trunc('hour', pickup_datetime) AS datetime_hour,
                 base_passenger_fare AS fare, driver_pay, trip_miles, trip_time / 60.0 AS minutes,
                 (PULocationID <> 1 AND DOLocationID NOT IN (1, 264, 265)
                  AND coalesce(shared_match_flag, 'N') <> 'Y' AND coalesce(wav_match_flag, 'N') <> 'Y') AS floor_eligible
          FROM raw WHERE {all_pass})
        SELECT t.*, w.precip_mm, w.rain6h_mm,
               CASE WHEN t.floor_eligible THEN {FLOOR_PER_MILE} * trip_miles + {FLOOR_PER_MINUTE} * minutes END AS floor_pay
        FROM t LEFT JOIN wlookup w ON w.pu_zone_id = t.pu_zone_id AND w.hour_naive = t.datetime_hour
    """)
    con.unregister("wlookup")
    n_missing = con.execute("SELECT count(*) FROM trips WHERE precip_mm IS NULL OR rain6h_mm IS NULL").fetchone()[0]
    miss_share = n_missing / n_kept
    print(f"  trips with missing weather (dropped): {n_missing:,} ({miss_share:.3%})")
    # Gate (revised 2026-12-03 from <2%): whole-city upstream MRMS gaps; see header. Warn at 2-5%, assert above 5%.
    assert miss_share < 0.05, f"weather match failure: {miss_share:.2%} missing (>5%)"
    if miss_share >= 0.02:
        print(f"  WARNING: {miss_share:.2%} of trips lack weather (2-5%): whole-city upstream MRMS gap hours, dropped")
    attr.append({"month": mm, "rule": "missing_weather", "n_dropped": int(n_missing), "n_raw": n_raw,
                 "share_dropped": n_missing / n_raw})
    con.execute("DELETE FROM trips WHERE precip_mm IS NULL OR rain6h_mm IS NULL")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE trips2 AS
        SELECT *,
          CASE WHEN precip_mm >= {CUR_HEAVY_MM} AND rain6h_mm >= {R6_HEAVY_MM} THEN 'both_heavy'
               WHEN precip_mm >= {CUR_HEAVY_MM} THEN 'cur_heavy'
               WHEN rain6h_mm >= {R6_HEAVY_MM} THEN 'r6_heavy'
               WHEN precip_mm < {DRY_MM} AND rain6h_mm < {DRY_MM} THEN 'dry'
               ELSE 'other' END AS state,
          (datetime_hour >= TIMESTAMP '{d_lo}' AND datetime_hour < TIMESTAMP '{d_hi}') AS ida_during,
          (isodow(pu_ts) - 1) * 24 + hour(pu_ts) AS how,
          CAST(pu_ts AS DATE) AS date
        FROM trips
    """)
    con.execute("DROP TABLE trips")
    elig = con.execute("SELECT platform, floor_eligible, count(*) n FROM trips2 GROUP BY ALL ORDER BY ALL").fetchdf()
    print("  floor eligibility counts:\n" + elig.to_string(index=False))
    return attr, n_kept


def fit_dry_model(sample: pd.DataFrame):
    """Per platform, OLS of driver_pay and fare on miles, minutes, 168 hour-of-week dummies (no intercept)."""
    rows, models = [], {}
    for plat, g in sample.groupby("platform"):
        n = len(g)
        how = g["how"].to_numpy()
        counts = np.bincount(how, minlength=168)
        thin = np.where(counts < 30)[0]
        if len(thin):
            print(f"  WARNING {plat}: {len(thin)} hour-of-week bins with <30 fit trips; empty bins' gamma set to mean of non-empty bins' gammas")
        assert n > 500, f"{plat}: only {n} dry fit trips"
        X = np.zeros((n, 2 + 168))
        X[:, 0] = g["trip_miles"].to_numpy()
        X[:, 1] = g["minutes"].to_numpy()
        X[np.arange(n), 2 + how] = 1.0
        models[plat] = {}
        for outcome, ycol in [("driver_pay", "driver_pay"), ("fare", "fare")]:
            y = g[ycol].to_numpy()
            beta = np.linalg.lstsq(X, y, rcond=None)[0]
            empty = counts == 0  # lstsq min-norm gives 0 for empty dummies; fill with the mean of observed bins
            if empty.any():
                beta[2 + np.where(empty)[0]] = beta[2:][~empty].mean()
            yhat = X @ beta
            r2 = 1 - ((y - yhat) ** 2).sum() / ((y - y.mean()) ** 2).sum()
            models[plat][outcome] = beta
            terms = ["miles", "minutes"] + [f"how_{h}" for h in range(168)]
            rows += [{"platform": plat, "outcome": outcome, "term": t, "estimate": float(b), "n_fit": n, "r2": float(r2)}
                     for t, b in zip(terms, beta)]
            print(f"  {plat} {outcome}: n_fit {n:,}, R2 {r2:.3f}, b_mi {beta[0]:.4f}, b_min {beta[1]:.4f}")
            if outcome == "driver_pay":
                print(f"     floor rates for comparison: {FLOOR_PER_MILE:.4f}/mi, {FLOOR_PER_MINUTE:.4f}/min")
                pay_hat = yhat
        cuts = np.quantile(pay_hat, np.arange(1, N_HAT_BINS) / N_HAT_BINS)
        models[plat]["cuts"] = cuts
        rows += [{"platform": plat, "outcome": "pay_hat", "term": f"ventile_cut_{k+1}", "estimate": float(c),
                  "n_fit": n, "r2": np.nan} for k, c in enumerate(cuts)]
    return models, pd.DataFrame(rows)


def build_scored(con, models: dict):
    """From trips2 create TEMP TABLE scored with pay_hat, fare_hat, residuals, hat_bin, floor fields."""
    parts = list(models.items())
    coef_rows = []
    for plat, m in parts:
        for h in range(168):
            coef_rows.append({"platform": plat, "how": h, "g_pay": m["driver_pay"][2 + h], "g_fare": m["fare"][2 + h]})
    gam = pd.DataFrame(coef_rows)
    slope = pd.DataFrame([{"platform": p, "pay_mi": m["driver_pay"][0], "pay_min": m["driver_pay"][1],
                           "fare_mi": m["fare"][0], "fare_min": m["fare"][1],
                           **{f"c{k+1}": m["cuts"][k] for k in range(N_HAT_BINS - 1)}} for p, m in parts])
    con.register("gam", gam)
    con.register("slope", slope)
    bin_expr = "1 + " + " + ".join([f"(pay_hat >= c{k})::INTEGER" for k in range(1, N_HAT_BINS)])
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE scored AS
        WITH j AS (
          SELECT t.*, s.pay_mi * t.trip_miles + s.pay_min * t.minutes + g.g_pay AS pay_hat,
                 s.fare_mi * t.trip_miles + s.fare_min * t.minutes + g.g_fare AS fare_hat,
                 {", ".join(f"s.c{k}" for k in range(1, N_HAT_BINS))}
          FROM trips2 t JOIN slope s USING (platform) JOIN gam g ON g.platform = t.platform AND g.how = t.how)
        SELECT platform, pu_zone_id, date, datetime_hour, state, ida_during, floor_eligible, fare, driver_pay,
               trip_miles, minutes, floor_pay, pay_hat, fare_hat,
               driver_pay - pay_hat AS resid_pay, fare - fare_hat AS resid_fare,
               driver_pay / fare AS driver_share,
               ({bin_expr})::INTEGER AS hat_bin,
               driver_pay / floor_pay AS pay_floor_ratio,
               (floor_eligible AND abs(driver_pay - floor_pay) <= greatest(0.05, 0.01 * floor_pay)) AS at_floor,
               (floor_eligible AND driver_pay < floor_pay - greatest(0.05, 0.01 * floor_pay)) AS below_floor
        FROM j
    """)
    con.unregister("gam")
    con.unregister("slope")


def collapse_month(con, mm: str, n_kept: int):
    n_scored = con.execute("SELECT count(*) FROM scored").fetchone()[0]
    n_miss = con.execute("SELECT count(*) FROM trips2").fetchone()[0]
    assert n_scored == n_miss, f"model join dropped trips: {n_scored:,} vs {n_miss:,}"
    med = con.execute("SELECT median(driver_share) FROM scored").fetchone()[0]
    assert 0.2 < med < 1.0, f"median driver_share {med:.3f} out of range"
    fpm = con.execute("SELECT median(fare / trip_miles) FROM scored WHERE state = 'dry'").fetchone()[0]
    print(f"  median driver_share {med:.3f} (expect 0.6-0.9); median dry-hour fare/mile ${fpm:.2f}")

    cells = con.execute("""
        SELECT platform, pu_zone_id, date, state, ida_during, hat_bin,
               count(*)::INTEGER AS n_trips, sum(driver_pay) AS sum_pay, sum(fare) AS sum_fare,
               sum(driver_share) AS sum_driver_share, sum(pay_hat) AS sum_pay_hat, sum(fare_hat) AS sum_fare_hat,
               sum(resid_pay) AS sum_resid_pay, sum(resid_fare) AS sum_resid_fare,
               count(*) FILTER (WHERE floor_eligible)::INTEGER AS n_eligible,
               count(*) FILTER (WHERE at_floor)::INTEGER AS n_at_floor,
               count(*) FILTER (WHERE below_floor)::INTEGER AS n_below_floor,
               coalesce(sum(floor_pay), 0) AS sum_floor,
               coalesce(sum(ln(pay_floor_ratio)) FILTER (WHERE floor_eligible), 0) AS sum_log_pay_floor
        FROM scored GROUP BY ALL
    """).fetchdf()
    assert int(cells["n_trips"].sum()) == n_scored
    cells["date"] = pd.to_datetime(cells["date"]).dt.date  # -> Arrow date32

    hist = con.execute(f"""
        SELECT platform, state, ida_during,
               CASE WHEN pay_floor_ratio < {RATIO_LO} THEN -1 WHEN pay_floor_ratio >= {RATIO_HI} THEN 100000
                    ELSE floor((pay_floor_ratio - {RATIO_LO}) / {RATIO_W})::INTEGER END AS k, count(*) AS n_trips
        FROM scored WHERE floor_eligible GROUP BY ALL
    """).fetchdf()

    hourly = con.execute(f"""
        SELECT platform, datetime_hour AS hour_naive, count(*) AS n_trips, avg(fare) AS mean_fare,
               avg(driver_pay) AS mean_pay, avg(driver_share) AS mean_driver_share,
               avg(CASE WHEN floor_eligible THEN at_floor::INTEGER END) AS share_at_floor,
               avg(resid_pay) AS mean_resid_pay, avg(resid_fare) AS mean_resid_fare
        FROM scored WHERE datetime_hour >= TIMESTAMP '{HOURLY_LO}' AND datetime_hour < TIMESTAMP '{HOURLY_HI}'
        GROUP BY ALL
    """).fetchdf()

    sc = con.execute("""
        SELECT platform, state, count(*) AS n_trips, count(DISTINCT date) AS n_dates,
               count(*) FILTER (WHERE ida_during) AS n_ida_during FROM scored GROUP BY ALL
    """).fetchdf()
    return cells, hist, hourly, sc


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", default="07,08,09")
    ap.add_argument("--force", action="store_true", help="overwrite existing outputs")
    args = ap.parse_args()
    months = [m.strip().zfill(2) for m in args.months.split(",")]
    outs = [CELLS_PATH, ATTRITION_PATH, COEFS_PATH, HIST_PATH, HOURLY_PATH]
    exist = [p for p in outs if p.exists()]
    if exist and not args.force:
        sys.exit("Outputs already exist (use --force after confirming): " + ", ".join(str(p) for p in exist))
    SUM_DIR.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    during = ida_during_naive()
    print(f"Ida 'during' window (naive local wall clock, from {IDA_JSON.name}): {during[0]} to {during[1]}")
    lookup = build_lookup(during)
    con = duckdb.connect()
    con.execute("PRAGMA threads=16")
    spill = Path(tempfile.gettempdir()) / "duckdb_pay_floor"
    spill.mkdir(exist_ok=True)
    con.execute(f"PRAGMA temp_directory='{spill.as_posix()}'")
    con.execute("PRAGMA memory_limit='12GB'")

    # ---------- Pass 1: dry-hour fit sample ----------
    samples, attr_all, n_kept_by_month = [], [], {}
    henri = ", ".join(f"DATE '{d}'" for d in HENRI_DATES)
    for mm in months:
        attr, n_kept = prepare_month(con, mm, lookup, during)
        attr_all += attr
        n_kept_by_month[mm] = n_kept
        s = con.execute(f"""
            SELECT platform, how, trip_miles, minutes, driver_pay, fare
            FROM (SELECT * FROM trips2 WHERE state = 'dry' AND floor_eligible AND NOT ida_during
                         AND date NOT IN ({henri}))
            USING SAMPLE {FIT_PCT} PERCENT (bernoulli, {SAMPLE_SEED})
        """).fetchdf()
        print(f"  dry fit sample ({FIT_PCT}% Bernoulli, seed {SAMPLE_SEED}): {len(s):,} trips")
        samples.append(s)
    pd.DataFrame(attr_all).to_csv(ATTRITION_PATH, index=False)
    sample = pd.concat(samples, ignore_index=True)
    del samples
    print(f"\nFitting dry-hour models on {len(sample):,} pooled trips")
    models, coefs = fit_dry_model(sample)
    coefs.to_csv(COEFS_PATH, index=False)
    del sample

    # ---------- Pass 2: predict and collapse ----------
    cells_l, hist_l, hourly_l, sc_l = [], [], [], []
    for mm in months:
        _, n_kept = prepare_month(con, mm, lookup, during)
        build_scored(con, models)
        c, h, hr, sc = collapse_month(con, mm, n_kept)
        cells_l.append(c); hist_l.append(h); hourly_l.append(hr); sc.insert(0, "month", mm); sc_l.append(sc)
        print(f"  month {mm}: {len(c):,} cells")
        con.execute("DROP TABLE IF EXISTS scored")
        con.execute("DROP TABLE IF EXISTS trips2")

    # cells
    cells = pd.concat(cells_l, ignore_index=True)
    key = ["platform", "pu_zone_id", "date", "state", "ida_during", "hat_bin"]
    assert not cells.duplicated(key).any(), "duplicate cell keys"
    assert not cells[key].isna().any().any(), "NaN in cell keys"
    cells["pu_zone_id"] = cells["pu_zone_id"].astype("int32")
    cells["platform"] = cells["platform"].astype(str)
    cells["state"] = cells["state"].astype(str)
    cells["hat_bin"] = cells["hat_bin"].astype("int32")
    cells["ida_during"] = cells["ida_during"].astype(bool)
    print(cells.dtypes.to_string())
    cells.to_parquet(CELLS_PATH, index=False, engine="pyarrow")
    chk = pd.read_parquet(CELLS_PATH, engine="pyarrow", columns=["date", "pu_zone_id", "n_trips"])
    print(f"Written {len(chk):,} rows x {cells.shape[1]} cols to {CELLS_PATH} ({CELLS_PATH.stat().st_size/1e6:.0f} MB); "
          f"date {chk['date'].min()} to {chk['date'].max()}; zones {chk['pu_zone_id'].nunique()}; trips {int(chk['n_trips'].sum()):,}")

    # ratio histogram
    hist = pd.concat(hist_l, ignore_index=True).groupby(["platform", "state", "ida_during", "k"], as_index=False)["n_trips"].sum()
    hist["ratio_bin_lo"] = np.where(hist["k"] < 0, UNDERFLOW_LO,
                                    np.where(hist["k"] >= 100000, OVERFLOW_LO, np.round(RATIO_LO + RATIO_W * hist["k"], 2)))
    hist[["platform", "state", "ida_during", "ratio_bin_lo", "n_trips"]].to_csv(HIST_PATH, index=False)

    # hourly series, ISO with offset (naive wall clock localized to America/New_York)
    hourly = pd.concat(hourly_l, ignore_index=True)
    hourly["datetime_hour"] = (hourly["hour_naive"].dt.tz_localize("America/New_York")
                               .apply(lambda t: t.isoformat()))
    hourly.drop(columns="hour_naive").sort_values(["platform", "datetime_hour"]).to_csv(HOURLY_PATH, index=False)

    # ---------- Built-in checks ----------
    print("\n=== Built-in checks ===")
    for mm, n in n_kept_by_month.items():
        print(f"filtered trips {mm}: {n:,}")
    sc = pd.concat(sc_l, ignore_index=True)
    print("\ntrips by platform x state (all months):")
    print(sc.groupby(["platform", "state"])["n_trips"].sum().unstack(fill_value=0).to_string())
    dates = cells.groupby(["platform", "state"])["date"].nunique().unstack(fill_value=0)
    print("distinct dates by platform x state:")
    print(dates.to_string())
    print("\nFloor mass point (dry, floor-eligible trips, ratio in [0.80, 1.50]):")
    dry = hist[(hist["state"] == "dry")].groupby(["platform", "ratio_bin_lo"], as_index=False)["n_trips"].sum()
    dcell = cells[cells["state"] == "dry"].groupby("platform")[["n_at_floor", "n_below_floor", "n_eligible"]].sum()
    for plat in sorted(dry["platform"].unique()):
        d = dry[(dry["platform"] == plat) & (dry["ratio_bin_lo"] >= 0.80) & (dry["ratio_bin_lo"] < 1.50)]
        if d.empty:
            print(f"  {plat}: no dry eligible trips in range"); continue
        mode = d.loc[d["n_trips"].idxmax(), "ratio_bin_lo"]
        ne = dcell.loc[plat, "n_eligible"]
        print(f"  {plat}: modal ratio bin lo {mode:.2f} (bin width 0.01); share at floor {dcell.loc[plat,'n_at_floor']/ne:.3%}; "
              f"share below floor {dcell.loc[plat,'n_below_floor']/ne:.3%}; n_eligible {int(ne):,}")
        if plat in ("Uber", "Lyft") and not (0.97 <= mode <= 1.03):
            print(f"  >>> DECISION POINT: {plat} modal ratio {mode:.2f} outside [0.97, 1.03]; do not rescale constants without approval")
    print(f"\nTotal build time {time.time() - t0:.0f}s\nDone.")


if __name__ == "__main__":
    main()
