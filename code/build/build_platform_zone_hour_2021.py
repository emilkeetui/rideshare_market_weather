# ============================================================
# Script: build_platform_zone_hour_2021.py
# Purpose: Collapse all 2021 HVFHV trips to pickup zone x pickup hour x platform
#          (Uber, Lyft, Via): trip counts, engaged driver-seconds (sum trip_time),
#          and wait (pickup - request). Feeds code/analysis/platform_storm_trips.r,
#          the full-year test of how each platform's trip count, share, engaged
#          driver time and wait change in heavy rain.
# Inputs: raw_data/hvfhv/fhvhv_tripdata_2021-MM.parquet (DuckDB scan, 8 columns)
# Outputs: clean_data/platform_zone_hour_2021.parquet
#          output/sum/platform_zone_hour_2021_build_log.csv
# Filters: FILTER_RULES_SQL from build_od_weather_cells.py (same thresholds as
#          clean_hvfhv.py, plus access-a-ride dropped), plus pickup inside the
#          file's own month so keys are unique across files.
# Wait: pickup_datetime - request_datetime in seconds; averaged only over trips with
#          0 <= wait <= 7200 s (n_wait counts them). Wait is unreliable for some
#          bases; the share of trips with a valid wait is logged per platform.
# Timezones: TLC timestamps are naive local wall clock (America/New_York). Hours
#          are truncated in wall-clock time, then localized to America/New_York.
#          DST fall-back (2021-11-07 01:00) is ambiguous in wall-clock data: that
#          wall-clock hour is dropped (one hour of the year). Spring-forward
#          02:00 does not exist and has no trips.
# Author: EK  Date: 2026-12-13
# ============================================================

import time
from pathlib import Path

import duckdb
import pandas as pd

from build_od_weather_cells import FILTER_RULES_SQL, PLATFORM_MAP

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HVFHV_DIR = PROJECT_ROOT / "raw_data" / "hvfhv"
OUT_PATH = PROJECT_ROOT / "clean_data" / "platform_zone_hour_2021.parquet"
LOG_PATH = PROJECT_ROOT / "output" / "sum" / "platform_zone_hour_2021_build_log.csv"


def build_month(con: duckdb.DuckDBPyConnection, mm: int) -> tuple[pd.DataFrame, dict]:
    src = HVFHV_DIR / f"fhvhv_tripdata_2021-{mm:02d}.parquet"
    size_mb = src.stat().st_size / 1e6
    start = f"2021-{mm:02d}-01"
    end = f"{2021 + (mm == 12)}-{mm % 12 + 1:02d}-01"
    where = " AND ".join(f"({sql})" for _, sql in FILTER_RULES_SQL)
    plat_case = "CASE hvfhs_license_num " + " ".join(
        f"WHEN '{k}' THEN '{v}'" for k, v in PLATFORM_MAP.items()) + " END"
    t0 = time.time()
    q = f"""
        WITH t AS (
          SELECT PULocationID::INT AS pu_zone_id,
                 date_trunc('hour', pickup_datetime) AS hour_naive,
                 {plat_case} AS platform,
                 trip_time,
                 epoch(pickup_datetime) - epoch(request_datetime) AS wait_s
          FROM read_parquet('{src.as_posix()}')
          WHERE {where}
            AND pickup_datetime >= TIMESTAMP '{start}' AND pickup_datetime < TIMESTAMP '{end}'
        )
        SELECT pu_zone_id, hour_naive, platform,
               count(*) AS n_trips,
               sum(trip_time)::DOUBLE AS sum_trip_time_s,
               count(*) FILTER (WHERE wait_s BETWEEN 0 AND 7200) AS n_wait,
               sum(wait_s) FILTER (WHERE wait_s BETWEEN 0 AND 7200)::DOUBLE AS sum_wait_s
        FROM t GROUP BY ALL
    """
    df = con.sql(q).df()
    n_raw = con.sql(f"SELECT count(*) FROM read_parquet('{src.as_posix()}')").fetchone()[0]
    log = {"month": mm, "file_mb": round(size_mb, 1), "raw_rows": n_raw,
           "kept_trips": int(df["n_trips"].sum()), "cells": len(df),
           "seconds": round(time.time() - t0, 1)}
    print(log, flush=True)
    return df, log


def main() -> None:
    if OUT_PATH.exists():
        raise SystemExit(f"{OUT_PATH} exists: confirm with the user before overwriting.")
    total_mb = sum((HVFHV_DIR / f"fhvhv_tripdata_2021-{m:02d}.parquet").stat().st_size
                   for m in range(1, 13)) / 1e6
    print(f"Scanning 12 monthly files, {total_mb:,.0f} MB on disk (column-pruned scan).")
    con = duckdb.connect()
    parts, logs = [], []
    for mm in range(1, 13):
        df, log = build_month(con, mm)
        parts.append(df)
        logs.append(log)
    df = pd.concat(parts, ignore_index=True)
    assert df["platform"].notna().all(), "unmapped hvfhs_license_num"
    df = df[df["platform"].isin(["Uber", "Lyft", "Via"])].copy()

    # Wall-clock -> America/New_York. Ambiguous fall-back hour dropped (see header).
    df["datetime_hour"] = pd.to_datetime(df["hour_naive"]).dt.tz_localize(
        "America/New_York", ambiguous="NaT", nonexistent="NaT")
    n_amb = int(df["datetime_hour"].isna().sum())
    print(f"Dropped {n_amb:,} cells in the ambiguous DST fall-back hour "
          f"({int(df.loc[df['datetime_hour'].isna(), 'n_trips'].sum()):,} trips).")
    df = df[df["datetime_hour"].notna()].drop(columns="hour_naive")
    df["pu_zone_id"] = df["pu_zone_id"].astype("int32")
    for c in ["n_trips", "n_wait"]:
        df[c] = df[c].astype("int64")
    df = df[["pu_zone_id", "datetime_hour", "platform", "n_trips", "sum_trip_time_s",
             "n_wait", "sum_wait_s"]].sort_values(["datetime_hour", "pu_zone_id", "platform"])

    assert not df.duplicated(["pu_zone_id", "datetime_hour", "platform"]).any(), "duplicate keys"
    assert df[["pu_zone_id", "datetime_hour", "platform", "n_trips"]].notna().all().all()
    print(df.dtypes)
    df.to_parquet(OUT_PATH, engine="pyarrow", index=False)
    pd.DataFrame(logs).to_csv(LOG_PATH, index=False)

    # Validate after write
    chk = pd.read_parquet(OUT_PATH, engine="pyarrow")
    print(f"Wrote {OUT_PATH}: {len(chk):,} rows, {chk['pu_zone_id'].nunique()} zones, "
          f"{chk['datetime_hour'].min()} .. {chk['datetime_hour'].max()}, tz={chk['datetime_hour'].dt.tz}")
    by = chk.groupby("platform").agg(trips=("n_trips", "sum"), n_wait=("n_wait", "sum"))
    by["valid_wait_share"] = by["n_wait"] / by["trips"]
    print(by)
    monthly = chk.groupby(chk["datetime_hour"].dt.month)["n_trips"].sum()
    print("Trips per month (M):", (monthly / 1e6).round(2).to_dict())


if __name__ == "__main__":
    main()
