# ============================================================
# Script: build_multiapp_overlap.py
# Purpose: Estimate how many HVFHV vehicles were dispatched by BOTH Uber and Lyft in each
#          month, 2019-01 onward, by inclusion-exclusion on TLC's published aggregates. The
#          trip records carry no driver/vehicle ID, so this cannot be done from trips.
#            U, L, V, J = unique vehicles dispatched by Uber, Lyft, Via, Juno (company rows)
#            T          = unique vehicles across the whole "FHV - High Volume" class
#            E = U + L + V + J - T  (each vehicle on k companies contributes k - 1)
#          Bounds on O = |Uber ∩ Lyft|:  max(0, E - V - J) <= O <= min(E, U, L).
#          (A vehicle on 3-4 apps adds 2-3 to E, so E alone is not a valid cap; in 2019
#          Juno's fleet rode almost entirely on Uber/Lyft and E exceeds Lyft's fleet.)
#          After Via exits (2021-11+) V = J = 0, so the two bounds coincide and O = U + L - T.
#          Units are VEHICLES, not drivers: the company rows report only vehicles. The
#          industry unique_drivers/unique_vehicles ratio is carried along as context.
# Inputs: raw_data/hvfhv/tlc_aggregates/fhv_base_aggregate_report_2v9c-2k7f.csv
#         raw_data/hvfhv/tlc_aggregates/tlc_industry_indicators_v6kb-cqej.csv
#         (both from code/build/download_tlc_aggregates.py, accessed 2026-10-02)
# Outputs: clean_data/tlc_multiapp_overlap_monthly.parquet (one row per month)
# Timezone: none -- monthly calendar aggregates; month is a "YYYY-MM" string plus a
#           first-of-month date, no timestamps.
# Author: EK  Date: 2026-12-04
# ============================================================
import calendar
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "raw_data" / "hvfhv" / "tlc_aggregates"
OUT = ROOT / "clean_data" / "tlc_multiapp_overlap_monthly.parquet"
START = "2019-01"
COMPANIES = ["UBER", "LYFT", "VIA", "JUNO"]
TRIP_TOL = 0.02  # max relative gap between company-summed and industry trips

if OUT.exists():
    raise SystemExit(f"{OUT} exists -- confirm overwrite with the user before rebuilding")

# --- company-level unique vehicles and trips (pseudo-base rows UBER/LYFT/VIA/JUNO) ---
base = pd.read_csv(SRC / "fhv_base_aggregate_report_2v9c-2k7f.csv")
base = base[base["base_license_number"].isin(COMPANIES)].copy()
base["month"] = base["year"].astype(str) + "-" + base["month"].astype(int).map("{:02d}".format)
assert not base.duplicated(["base_license_number", "month"]).any(), "duplicate company-month rows"
veh = base.pivot(index="month", columns="base_license_number", values="unique_dispatched_vehicles")
trips = base.pivot(index="month", columns="base_license_number", values="total_dispatched_trips")
veh = veh.reindex(columns=COMPANIES).fillna(0).astype("int64")  # absent company-month = not operating
comp = pd.DataFrame({
    "veh_uber": veh["UBER"], "veh_lyft": veh["LYFT"], "veh_via": veh["VIA"], "veh_juno": veh["JUNO"],
    "trips_companies": trips.reindex(columns=COMPANIES).fillna(0).sum(axis=1).astype("int64"),
}).reset_index()

# --- industry totals for the High Volume class ---
ind = pd.read_csv(SRC / "tlc_industry_indicators_v6kb-cqej.csv")
ind = ind[ind["license_class"] == "FHV - High Volume"].rename(columns={
    "month_year": "month", "unique_vehicles": "veh_industry", "unique_drivers": "drivers_industry"})
ind = ind[["month", "veh_industry", "drivers_industry", "trips_per_day"]]

df = comp.merge(ind, on="month", how="inner", validate="1:1")
df = df[df["month"] >= START].sort_values("month").reset_index(drop=True)
df["month_date"] = pd.to_datetime(df["month"] + "-01").dt.date

# --- consistency gate: both files must count the same trip universe ---
days = df["month"].map(lambda m: calendar.monthrange(int(m[:4]), int(m[5:]))[1])
df["trips_industry"] = (df["trips_per_day"] * days).round().astype("int64")
df["trip_gap_rel"] = df["trips_companies"] / df["trips_industry"] - 1
df["trip_gap_flag"] = df["trip_gap_rel"].abs() > TRIP_TOL
print("Months failing trip-consistency gate:",
      df.loc[df["trip_gap_flag"], ["month", "trip_gap_rel"]].to_string(index=False) if df["trip_gap_flag"].any() else "none")

# --- inclusion-exclusion ---
U, L, V, J, T = (df[c] for c in ["veh_uber", "veh_lyft", "veh_via", "veh_juno", "veh_industry"])
assert (T <= U + L + V + J).all(), "industry vehicles exceed company sum"
assert (T >= pd.concat([U, L], axis=1).max(axis=1)).all(), "industry vehicles below largest company"
df["excess"] = U + L + V + J - T
df["overlap_hi"] = pd.concat([df["excess"], U, L], axis=1).min(axis=1)
df["overlap_lo"] = (df["excess"] - V - J).clip(lower=0)  # = U + L - T
df["point_identified"] = (V == 0) & (J == 0)
assert (df["overlap_lo"] <= df["overlap_hi"]).all(), "empty bound interval"

for b in ["lo", "hi"]:
    O = df[f"overlap_{b}"]
    df[f"share_union_{b}"] = O / (U + L - O)  # share of the Uber∪Lyft fleet on both
    df[f"share_uber_{b}"] = O / U              # share of Uber vehicles also on Lyft
    df[f"share_lyft_{b}"] = O / L              # share of Lyft vehicles also on Uber
df["drivers_per_vehicle"] = df["drivers_industry"] / T

df = df.drop(columns="trips_per_day")
print(df.dtypes)
OUT.parent.mkdir(exist_ok=True)
df.to_parquet(OUT, engine="pyarrow", index=False)

# --- post-write validation ---
chk = pd.read_parquet(OUT, engine="pyarrow")
key = ["veh_uber", "veh_lyft", "veh_industry", "overlap_lo", "overlap_hi"]
assert len(chk) > 0 and not chk[key].isna().any().any()
share_cols = [c for c in chk if c.startswith("share_")]
assert ((chk[share_cols] >= 0) & (chk[share_cols] <= 1)).all().all(), "share outside [0,1]"
print(f"Wrote {OUT}: {len(chk)} rows, {chk['month'].min()} .. {chk['month'].max()}")
print(chk.loc[chk["month"].isin(["2019-06", "2021-09", "2022-09", chk["month"].max()]),
              ["month", "veh_uber", "veh_lyft", "veh_via", "veh_juno", "veh_industry",
               "overlap_lo", "overlap_hi", "share_union_lo", "share_union_hi", "trip_gap_rel"]].to_string(index=False))
