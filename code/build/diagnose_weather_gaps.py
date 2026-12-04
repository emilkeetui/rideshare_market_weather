# ============================================================
# Script: diagnose_weather_gaps.py
# Purpose: Diagnostic for the weather-match gate failure in build_pay_floor_cells.py. Lists
#          every hour (Jul-Sep 2021) with missing precip_mm or rain6h_mm in the zone x hour
#          lookup, compares each gap hour to ASOS station rain and to the MRMS hours either
#          side, flags gaps that touch the Ida / Elsa / Henri protected sets, and counts the
#          trips lost. Writes nothing to clean_data/.
# Inputs: clean_data/weather_zone_hour.parquet, clean_data/rain6h_zone_hour_2021.parquet
#         (via build_pay_floor_cells.build_lookup); clean_data/ida_event_windows.json;
#         raw_data/weather/asos/asos_nyc_2019_2026.csv; clean_data/od_weather_cells_2021/
#         cells_2021-{07,09}.parquet (columns datetime_hour, pu_zone_id, n_trips only)
# Outputs: stdout; CSV at --out (default: none)
# Usage: python code/build/diagnose_weather_gaps.py [--out PATH]   (run from the project root)
# Timezones: lookup and TLC hours are naive local wall clock (America/New_York). ASOS `valid` is
#          UTC; converted as in define_event_windows.py (tz_localize UTC -> tz_convert
#          America/New_York -> floor hour), then the tz label is dropped. ASOS `M` (missing) is
#          NOT filled with 0: a missing report must not count as dry.
# Author: EK  Date: 2026-12-03
# ============================================================

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_pay_floor_cells import ida_during_naive, build_lookup  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ASOS_PATH = PROJECT_ROOT / "raw_data" / "weather" / "asos" / "asos_nyc_2019_2026.csv"
CELLS_DIR = PROJECT_ROOT / "clean_data" / "od_weather_cells_2021"
LO, HI = pd.Timestamp("2021-07-01"), pd.Timestamp("2021-10-01")
H = pd.Timedelta(hours=1)


def asos_by_hour() -> pd.DataFrame:
    a = pd.read_csv(ASOS_PATH, usecols=["station", "valid", "p01i"], na_values=["M"])
    a["valid"] = pd.to_datetime(a["valid"])
    a = a[(a["valid"] >= "2021-06-30") & (a["valid"] < "2021-10-02")].copy()  # UTC; avoids other years' DST-ambiguous hours
    # ASOS timestamps are UTC (see define_event_windows.py lines 44-51).
    local = a["valid"].dt.tz_localize("UTC").dt.tz_convert("America/New_York").dt.floor("h")
    a["hour_naive"] = local.dt.tz_localize(None)  # drop label -> naive wall clock
    a = a[(a["hour_naive"] >= LO - 12 * H) & (a["hour_naive"] < HI)]
    sh = a.groupby(["hour_naive", "station"], as_index=False)["p01i"].max()  # NaN if every ob that hour is M
    g = sh.groupby("hour_naive").agg(asos_stations=("p01i", lambda s: int(s.notna().sum())), asos_max_p01i=("p01i", "max"))
    return g


def trips_lost(mm: str, gap_keys: pd.DataFrame) -> tuple[int, int]:
    c = pd.read_parquet(CELLS_DIR / f"cells_2021-{mm}.parquet", columns=["datetime_hour", "pu_zone_id", "n_trips"], engine="pyarrow")
    c["hour_naive"] = c["datetime_hour"].dt.tz_localize(None)
    c = c.drop(columns="datetime_hour")
    tot = int(c["n_trips"].sum())
    m = c.merge(gap_keys[["pu_zone_id", "hour_naive"]], on=["pu_zone_id", "hour_naive"], how="inner")
    return int(m["n_trips"].sum()), tot


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    lk = build_lookup(ida_during_naive())
    lk = lk[(lk["hour_naive"] >= LO) & (lk["hour_naive"] < HI)].copy()
    lk["miss_p"] = lk["precip_mm"].isna()
    lk["miss_r"] = lk["rain6h_mm"].isna()

    hourly = lk.groupby("hour_naive").agg(n_zones=("pu_zone_id", "size"), zones_miss_precip=("miss_p", "sum"),
                                          zones_miss_r6=("miss_r", "sum"), mrms_max_mm=("precip_mm", "max"))
    gaps = hourly[(hourly["zones_miss_precip"] > 0) | (hourly["zones_miss_r6"] > 0)].copy()
    gaps["whole_city_precip"] = gaps["zones_miss_precip"] == gaps["n_zones"]
    print(f"\nGap hours: {len(gaps)} (precip: {int((gaps['zones_miss_precip'] > 0).sum())}, rain6h: {int((gaps['zones_miss_r6'] > 0).sum())}); "
          f"partial-city gaps (some but not all zones missing): "
          f"{int(((gaps['zones_miss_precip'] > 0) & ~gaps['whole_city_precip']).sum())} precip hours")

    # MRMS neighbours: citywide max precip at nearest hour with precip present, before and after.
    present = hourly.loc[hourly["zones_miss_precip"] == 0, "mrms_max_mm"]
    pidx = present.index
    def nbr(t, direction):
        pos = pidx.searchsorted(t)
        if direction < 0:
            return float(present.iloc[pos - 1]) if pos > 0 else np.nan
        pos = pidx.searchsorted(t, side="right")
        return float(present.iloc[pos]) if pos < len(present) else np.nan
    gaps["mrms_prev_max_mm"] = [nbr(t, -1) for t in gaps.index]
    gaps["mrms_next_max_mm"] = [nbr(t, +1) for t in gaps.index]

    gaps = gaps.join(asos_by_hour(), how="left")
    gaps["asos_stations"] = gaps["asos_stations"].fillna(0).astype(int)

    # Protected sets (Ida times from the JSON via ida_during_naive(); window end-exclusive).
    d_lo, d_hi = (pd.Timestamp(x) for x in ida_during_naive())
    idx = gaps.index.to_series()
    prot = pd.Series("", index=gaps.index)
    prot[(gaps["zones_miss_precip"] > 0) & (idx >= d_lo - 6 * H) & (idx < d_hi)] += "IDA_PRECIP "
    prot[(gaps["zones_miss_r6"] > 0) & (idx >= d_lo) & (idx < d_hi + 6 * H)] += "IDA_R6 "
    prot[idx.dt.strftime("%Y-%m-%d").isin(["2021-07-08", "2021-07-09"])] += "ELSA "
    prot[idx.dt.strftime("%Y-%m-%d").isin(["2021-08-21", "2021-08-22"])] += "HENRI "
    gaps["protected"] = prot.str.strip()
    print(f"Ida 'during' window used: {d_lo} to {d_hi} (naive local)")

    # Classification
    nb_max = gaps[["mrms_prev_max_mm", "mrms_next_max_mm"]].max(axis=1)
    dry = (gaps["asos_stations"] >= 2) & (gaps["asos_max_p01i"] < 0.01) & (nb_max < 0.1)
    wet = (gaps["asos_max_p01i"] >= 0.01) | (nb_max >= 1.0)
    gaps["class"] = np.where(wet, "wet", np.where(dry, "dry", "unknown"))

    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200); pd.set_option("display.max_columns", 30)
    cols = ["zones_miss_precip", "zones_miss_r6", "n_zones", "asos_stations", "asos_max_p01i",
            "mrms_prev_max_mm", "mrms_next_max_mm", "protected", "class"]
    print("\n" + gaps[cols].to_string())
    print("\nClass counts:\n" + gaps["class"].value_counts().to_string())
    print("Protected-set hits:\n" + (gaps["protected"] != "").sum().__str__() + " gap hours flagged\n" +
          gaps.loc[gaps["protected"] != "", cols].to_string() if (gaps["protected"] != "").any() else "Protected-set hits: none")

    # Trips lost (existing OD cells; same filters as the pay-floor build)
    gap_keys = lk.loc[lk["miss_p"] | lk["miss_r"], ["pu_zone_id", "hour_naive"]]
    print("\nTrips lost to missing weather (from OD cells):")
    for mm in ("07", "08", "09"):
        n, tot = trips_lost(mm, gap_keys)
        print(f"  {mm}: {n:,} of {tot:,} ({n / tot:.3%})")
    if args.out:
        gaps[cols].to_csv(args.out)
        print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
