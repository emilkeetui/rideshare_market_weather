# ============================================================
# Script: build_disaster_catalog.py
# Purpose: Build the NYC weather-disaster event catalog 2019 -> latest: one row per
#          event (NCEI Storm Events episodes merged into events, matched to NHC
#          tropical-cyclone tracks), with observed-weather windows from MRMS/ASOS,
#          impacts (NCEI, NFIP, FEMA IHP/PA, 311), FEMA declarations, NWS watch/
#          warning timing, and a borough-level table. Plan:
#          .claude/plans/nyc-disaster-event-catalog.md
# Inputs:  raw_data/disasters/{storm_events,openfema,tc_tracks,nws_vtec,cpi}/
#          raw_data/weather/{ghcnd,coops,asos/asos_nyc_2019_2026.csv}
#          raw_data/flooding/nyc311/nyc311_flooding_2019_today.csv
#          raw_data/taxi_zones/{taxi_zone_lookup.csv,taxi_zones_shp/}
#          clean_data/weather_zone_hour.parquet  (MRMS rain, tz America/New_York)
#          raw_data/hvfhv/ (file names only, for in_hvfhv_coverage)
#          raw_data/disasters/manual/nyc_disaster_manual.csv (optional)
# Outputs: clean_data/disaster/nyc_disaster_events.{parquet,csv}
#          clean_data/disaster/nyc_disaster_event_borough.parquet
#          clean_data/disaster/nyc_disaster_ncei_records.parquet
#          clean_data/disaster/nyc_disaster_review.csv
#          clean_data/disaster/nyc_disaster_codebook.md
# Timezones: every timestamp stored is America/New_York (tz-aware). Conversions happen
#          once, at the input boundary of each source:
#            Storm Events  local clock of the offset literally given in CZ_TIMEZONE
#                          (e.g. EST-5 = UTC-5, i.e. local STANDARD time all year) -> UTC -> NY
#            ASOS / MRMS / VTEC / CO-OPS (time_zone=gmt)  UTC -> NY
#            NYC 311       naive NYC local wall clock (Socrata floating timestamp) -> NY
#            GHCN-Daily    local calendar dates (kept as dates)
# Author: EK  Date: 2026-12-02
# ============================================================

import glob
import json
import math
import re
import sys
from datetime import date
from pathlib import Path

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW = PROJECT_ROOT / "raw_data"
OUT_DIR = PROJECT_ROOT / "clean_data" / "disaster"
NY = "America/New_York"

# ---- constants (plan Step 2) ----
MERGE_GAP_HOURS = 12            # merge NCEI episodes whose windows are within this gap
TC_MATCH_RADIUS_KM = 500        # attach a TC to an NCEI event if closest approach <= this
TC_ONLY_RADIUS_KM = 300         # add a TC-only row (no NCEI record) if closest approach <= this
RAIN_RUN_THRESHOLD_MM = 2.5     # citywide zone-max hourly MRMS rain defining a rain run
WIND_RUN_THRESHOLD_MS = 12.0    # ASOS max(gust, sustained) defining a wind run
SEARCH_PAD_HOURS = 12           # observed-window search region = NCEI/track window +- this
TC_MATCH_TIME_PAD_HOURS = 24
PRE_MAX_HOURS = 72
POST_HOURS = 72
KT_TO_MS = 0.514444
CPI_BASE_YEAR = 2024
CENTRAL_PARK = (40.7812, -73.9665)   # lat, lon
LONG_EVENT_HOURS = 48                # review flag

# NYC geography: Storm Events (CZ_TYPE, CZ_FIPS) -> borough
NCEI_BOROUGH = {
    ("C", 5): "Bronx", ("C", 47): "Brooklyn", ("C", 61): "Manhattan",
    ("C", 81): "Queens", ("C", 85): "Staten Island",
    ("Z", 72): "Manhattan", ("Z", 73): "Bronx", ("Z", 74): "Staten Island",
    ("Z", 75): "Brooklyn", ("Z", 176): "Queens", ("Z", 178): "Queens",
}
COUNTY_FIPS_BOROUGH = {"36005": "Bronx", "36047": "Brooklyn", "36061": "Manhattan",
                       "36081": "Queens", "36085": "Staten Island"}
COUNTY_NAME_BOROUGH = {"Bronx (County)": "Bronx", "Kings (County)": "Brooklyn",
                       "New York (County)": "Manhattan", "Queens (County)": "Queens",
                       "Richmond (County)": "Staten Island"}
BOROUGHS = ["Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island"]
BOROUGH_311 = {"BRONX": "Bronx", "BROOKLYN": "Brooklyn", "MANHATTAN": "Manhattan",
               "QUEENS": "Queens", "STATEN ISLAND": "Staten Island"}

# NCEI EVENT_TYPE -> hazard flags and primary-type label
TYPE_RAIN = {"Flash Flood", "Flood", "Heavy Rain", "Tropical Storm", "Hurricane", "Hurricane (Typhoon)",
             "Tropical Depression"}
TYPE_WIND = {"Thunderstorm Wind", "High Wind", "Strong Wind", "Tropical Storm", "Hurricane",
             "Hurricane (Typhoon)"}
TYPE_SURGE = {"Coastal Flood", "Storm Surge/Tide"}
TYPE_TORNADO = {"Tornado", "Funnel Cloud", "Waterspout"}
TYPE_SNOW = {"Heavy Snow", "Winter Storm", "Winter Weather", "Blizzard", "Ice Storm", "Sleet",
             "Lake-Effect Snow"}
TYPE_HEAT = {"Heat", "Excessive Heat"}
TYPE_COLD = {"Cold/Wind Chill", "Extreme Cold/Wind Chill", "Frost/Freeze", "Wind Chill"}
TYPE_TROPICAL = {"Tropical Storm", "Hurricane", "Hurricane (Typhoon)", "Tropical Depression"}
TYPE_PRIMARY = {  # NCEI EVENT_TYPE -> event_type_primary
    **{t: "tropical_cyclone" for t in TYPE_TROPICAL},
    **{t: "tornado" for t in TYPE_TORNADO},
    "Flash Flood": "flash_flood", "Flood": "flash_flood", "Heavy Rain": "flash_flood",
    **{t: "coastal_flood" for t in TYPE_SURGE},
    **{t: "winter_storm" for t in TYPE_SNOW},
    "High Wind": "wind", "Strong Wind": "wind",
    "Thunderstorm Wind": "severe_thunderstorm", "Hail": "severe_thunderstorm",
    "Lightning": "severe_thunderstorm",
    **{t: "heat" for t in TYPE_HEAT}, **{t: "cold" for t in TYPE_COLD},
}
PRIMARY_PRIORITY = ["tropical_cyclone", "tornado", "flash_flood", "coastal_flood", "winter_storm",
                    "wind", "severe_thunderstorm", "heat", "cold", "other"]
# NWS VTEC phenomena relevant to each hazard (IEM vtec archive)
HAZARD_PHEN = {
    "rain": {"FF", "FA", "FL"}, "wind": {"HW", "WI", "EW", "SV"}, "surge": {"CF", "SS", "SU", "LS"},
    "tornado": {"TO"}, "snow": {"WS", "WW", "BZ", "IS", "LE", "ZR"}, "heat": {"EH", "HT", "XH"},
    "cold": {"EC", "WC", "CW"}, "tropical": {"TR", "HU", "SS", "TY"},
}
ASOS_GUST_STATIONS = ["LGA", "JFK"]   # KNYC (Central Park) is tree-sheltered
GHCN_CENTRAL_PARK = "USW00094728"


# ---------------- parsing helpers ----------------

def parse_damage(s) -> float:
    """NCEI damage strings: '10.00K', '1.5M', '2B', '', NaN, '0' -> USD float."""
    if s is None or (isinstance(s, float) and math.isnan(s)):
        return 0.0
    s = str(s).strip().upper()
    if not s:
        return 0.0
    mult = {"H": 1e2, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}
    if s[-1] in mult:
        return float(s[:-1] or 0) * mult[s[-1]]
    return float(s)


def selftest() -> None:
    cases = {"10.00K": 10_000.0, "1.5M": 1_500_000.0, "2B": 2e9, "": 0.0, "0": 0.0,
             "60.00M": 6e7, "0.00K": 0.0, " 5.5k ": 5500.0, None: 0.0, float("nan"): 0.0}
    for k, v in cases.items():
        got = parse_damage(k)
        assert abs(got - v) < 1e-6, f"parse_damage({k!r}) = {got}, expected {v}"
    assert saffir_simpson(33) == "TD" and saffir_simpson(34) == "TS" and saffir_simpson(64) == "Cat 1"
    assert saffir_simpson(137) == "Cat 5"
    print("selftest OK: parse_damage + saffir_simpson")


def saffir_simpson(kt: float) -> str:
    if kt is None or (isinstance(kt, float) and math.isnan(kt)):
        return "NA"
    for thr, lab in ((137, "Cat 5"), (113, "Cat 4"), (96, "Cat 3"), (83, "Cat 2"), (64, "Cat 1"), (34, "TS")):
        if kt >= thr:
            return lab
    return "TD"


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dl = np.radians(lon2) - np.radians(lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def hour_floor(ts: pd.Timestamp) -> pd.Timestamp:
    """Floor a tz-aware timestamp to the hour via UTC (DST-safe), return tz NY."""
    return ts.tz_convert("UTC").floor("h").tz_convert(NY)


def hour_ceil(ts: pd.Timestamp) -> pd.Timestamp:
    return ts.tz_convert("UTC").ceil("h").tz_convert(NY)


def phase_bounds(start, end, first_wow):
    """pre/post bounds for the hourly lookup (shared with build_disaster_event_hours.py).
    pre = max(first watch/warning, start - PRE_MAX_HOURS) -> start; post = end -> end + POST_HOURS."""
    pre_floor = start - pd.Timedelta(hours=PRE_MAX_HOURS)
    pre_start = pre_floor if pd.isna(first_wow) else max(first_wow, pre_floor)
    pre_start = min(pre_start, start)
    return hour_floor(pre_start), hour_ceil(end + pd.Timedelta(hours=POST_HOURS))


# ---------------- loaders ----------------

def load_zones() -> pd.DataFrame:
    """Taxi zones in the five boroughs with polygon area (EPSG:2263 ft^2 -> mi^2)."""
    lk = pd.read_csv(RAW / "taxi_zones" / "taxi_zone_lookup.csv")
    lk = lk[lk["Borough"].isin(BOROUGHS)].rename(columns={"LocationID": "pu_zone_id", "Borough": "borough"})
    shp = glob.glob(str(RAW / "taxi_zones" / "taxi_zones_shp" / "**" / "*.shp"), recursive=True)
    assert shp, "taxi zone shapefile not found"
    g = gpd.read_file(shp[0])
    print(f"taxi zone shapefile CRS: {g.crs}")
    g = g.to_crs(2263)                      # NY State Plane Long Island, feet -> explicit area units
    assert g.crs.to_epsg() == 2263
    g["area_sqmi"] = g.geometry.area / (5280.0 ** 2)
    g = g.groupby("LocationID", as_index=False)["area_sqmi"].sum().rename(columns={"LocationID": "pu_zone_id"})
    z = lk.merge(g, on="pu_zone_id", how="left")
    assert z["area_sqmi"].notna().all(), "zones without area"
    print(f"zones in 5 boroughs: {len(z)}; total area {z.area_sqmi.sum():.1f} sq mi")
    return z[["pu_zone_id", "borough", "area_sqmi"]].astype({"pu_zone_id": "int32"})


def load_ncei() -> tuple[pd.DataFrame, pd.Timestamp]:
    """NYC Storm Events detail rows, with local-offset -> UTC -> NY conversion done here, once."""
    cols = ["BEGIN_YEARMONTH", "EPISODE_ID", "EVENT_ID", "STATE", "EVENT_TYPE", "CZ_TYPE", "CZ_FIPS", "CZ_NAME",
            "BEGIN_DATE_TIME", "CZ_TIMEZONE", "END_DATE_TIME", "INJURIES_DIRECT", "INJURIES_INDIRECT",
            "DEATHS_DIRECT", "DEATHS_INDIRECT", "DAMAGE_PROPERTY", "DAMAGE_CROPS", "WFO"]
    frames, max_ym = [], 0
    for f in sorted(glob.glob(str(RAW / "disasters" / "storm_events" / "StormEvents_details-*.csv.gz"))):
        d = pd.read_csv(f, usecols=cols, dtype=str)
        max_ym = max(max_ym, int(d["BEGIN_YEARMONTH"].max()))
        frames.append(d[d["STATE"] == "NEW YORK"])
    d = pd.concat(frames, ignore_index=True)
    d["CZ_FIPS"] = d["CZ_FIPS"].astype(int)
    key = list(zip(d["CZ_TYPE"], d["CZ_FIPS"]))
    d["borough"] = [NCEI_BOROUGH.get(k) for k in key]
    d = d[d["borough"].notna()].copy()
    print("NYC (CZ_TYPE, CZ_FIPS, CZ_NAME) in Storm Events:")
    print(d.groupby(["CZ_TYPE", "CZ_FIPS", "CZ_NAME", "borough"]).size().to_string())
    assert set(d["borough"]) == set(BOROUGHS), f"boroughs found: {sorted(set(d['borough']))}"

    # CZ_TIMEZONE like 'EST-5': literal UTC offset in hours (standard time, even in summer).
    off = d["CZ_TIMEZONE"].str.extract(r"(-?\d+)$")[0].astype(float)
    assert off.notna().all(), "unparseable CZ_TIMEZONE"
    for c, out in (("BEGIN_DATE_TIME", "begin"), ("END_DATE_TIME", "end")):
        naive = pd.to_datetime(d[c], format="%d-%b-%y %H:%M:%S")
        utc = (naive - pd.to_timedelta(off, unit="h")).dt.tz_localize("UTC")
        d[out + "_dt"] = utc.dt.tz_convert(NY)
        d[out + "_dt_raw_local"] = naive          # kept for the timezone check
    d["end_dt"] = d["end_dt"].where(d["end_dt"] >= d["begin_dt"], d["begin_dt"])
    for c in ("INJURIES_DIRECT", "INJURIES_INDIRECT", "DEATHS_DIRECT", "DEATHS_INDIRECT"):
        d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0).astype(int)
    d["damage_property_usd"] = d["DAMAGE_PROPERTY"].map(parse_damage)
    d["damage_crops_usd"] = d["DAMAGE_CROPS"].map(parse_damage)
    assert d["EPISODE_ID"].notna().all()
    cov_end = pd.Timestamp(year=max_ym // 100, month=max_ym % 100, day=1, tz=NY) + pd.offsets.MonthBegin(1)
    print(f"NCEI NYC rows: {len(d):,}; Storm Events coverage (latest BEGIN_YEARMONTH {max_ym}) ends {cov_end}")
    return d.reset_index(drop=True), cov_end


def load_fatalities(ncei: pd.DataFrame) -> pd.DataFrame:
    fs = sorted(glob.glob(str(RAW / "disasters" / "storm_events" / "StormEvents_fatalities-*.csv.gz")))
    f = pd.concat([pd.read_csv(x, dtype=str) for x in fs], ignore_index=True)
    f = f[f["EVENT_ID"].isin(set(ncei["EVENT_ID"]))].copy()
    print(f"NYC fatality rows: {len(f)}; locations: {f['FATALITY_LOCATION'].value_counts().to_dict()}")
    return f


def cluster_events(ncei: pd.DataFrame) -> pd.DataFrame:
    """Episodes -> windows -> merge windows within MERGE_GAP_HOURS. Returns episode->cluster map."""
    ep = ncei.groupby("EPISODE_ID").agg(start=("begin_dt", "min"), end=("end_dt", "max")).reset_index()
    ep = ep.sort_values("start").reset_index(drop=True)
    gap = pd.Timedelta(hours=MERGE_GAP_HOURS)
    cl, cur_end, cid = [], None, -1
    for s, e in zip(ep["start"], ep["end"]):
        if cur_end is None or s > cur_end + gap:
            cid += 1
            cur_end = e
        else:
            cur_end = max(cur_end, e)
        cl.append(cid)
    ep["cluster"] = cl
    print(f"NCEI episodes: {len(ep)} -> clusters: {ep['cluster'].nunique()}")
    return ep


def merge_clusters_by_tc(ep: pd.DataFrame, ts: pd.DataFrame) -> pd.DataFrame:
    """NCEI clusters inside the +-500 km track window of a storm that came within TC_ONLY_RADIUS_KM are one
    storm event (Henri produced a flash-flood cluster on 8/21 and another on 8/22)."""
    ep = ep.copy()
    for _, s in ts[ts["closest_km"] <= TC_ONLY_RADIUS_KM].sort_values("closest_time").iterrows():
        cw = ep.groupby("cluster").agg(start=("start", "min"), end=("end", "max"))
        hit = cw[(cw["start"] < s["near_end"]) & (cw["end"] > s["near_start"])].index
        if len(hit) > 1:
            print(f"merging {len(hit)} NCEI clusters inside the +-500 km track window of {s['name']} ({s['atcf_id']})")
            ep.loc[ep["cluster"].isin(hit), "cluster"] = hit.min()
    return ep


def load_tracks() -> pd.DataFrame:
    """HURDAT2 (Atlantic, 2019+) and IBTrACS for seasons after HURDAT's last year."""
    rows, last_year = [], 0
    path = sorted(glob.glob(str(RAW / "disasters" / "tc_tracks" / "hurdat2-1851-*.txt")))[-1]
    sid = name = None
    for line in open(path, encoding="utf-8"):
        p = [x.strip() for x in line.split(",")]
        if p[0][:2] == "AL" and len(p) >= 3 and len(p[0]) == 8:
            sid, name = p[0], p[1].title()
            last_year = max(last_year, int(sid[4:]))
            continue
        if sid is None or int(sid[4:]) < 2019:
            continue
        t = pd.Timestamp(f"{p[0]} {p[1]}")
        lat = float(p[4][:-1]) * (1 if p[4][-1] == "N" else -1)
        lon = float(p[5][:-1]) * (-1 if p[5][-1] == "W" else 1)
        wind = float(p[6]) if float(p[6]) > 0 else np.nan
        pres = float(p[7]) if float(p[7]) > 0 else np.nan
        rows.append((sid, name, t, lat, lon, wind, pres, p[3], p[2] == "L", "HURDAT2"))
    h = pd.DataFrame(rows, columns=["atcf_id", "name", "time_utc", "lat", "lon", "wind_kt", "pres_mb",
                                    "status", "is_landfall", "source"])
    ib = pd.read_csv(RAW / "disasters" / "tc_tracks" / "ibtracs.last3years.list.v04r01.csv", skiprows=[1],
                     low_memory=False, keep_default_na=False, na_values=["", " "],
                     usecols=["SID", "SEASON", "NAME", "BASIN", "ISO_TIME", "LAT", "LON", "USA_WIND", "USA_PRES",
                              "USA_STATUS", "USA_ATCF_ID", "USA_RECORD"])
    ib = ib[(ib["BASIN"] == "NA") & (ib["SEASON"] > last_year)].copy()
    ib["atcf_id"] = ib["USA_ATCF_ID"].fillna(ib["SID"])
    ibt = pd.DataFrame({
        "atcf_id": ib["atcf_id"], "name": ib["NAME"].str.title(), "time_utc": pd.to_datetime(ib["ISO_TIME"]),
        "lat": ib["LAT"], "lon": ib["LON"], "wind_kt": ib["USA_WIND"].where(ib["USA_WIND"] > 0),
        "pres_mb": ib["USA_PRES"].where(ib["USA_PRES"] > 0), "status": ib["USA_STATUS"].fillna(""),
        "is_landfall": ib["USA_RECORD"].fillna("").eq("L"), "source": "IBTrACS-provisional"})
    t = pd.concat([h, ibt], ignore_index=True).sort_values(["atcf_id", "time_utc"])
    t["time_utc"] = t["time_utc"].dt.tz_localize("UTC")
    print(f"HURDAT2 last season {last_year}; storms 2019+: HURDAT2 {h['atcf_id'].nunique()}, "
          f"IBTrACS (>{last_year}) {ibt['atcf_id'].nunique()}")
    return t


def summarize_tracks(t: pd.DataFrame) -> pd.DataFrame:
    """Hourly-interpolated distance to Central Park; closest approach per storm."""
    out = []
    for sid, g in t.groupby("atcf_id"):
        g = g.drop_duplicates("time_utc").set_index("time_utc")
        idx = pd.date_range(g.index.min().floor("h"), g.index.max().ceil("h"), freq="h", tz="UTC")
        base = g[["lat", "lon", "wind_kt", "pres_mb"]].reindex(g.index.union(idx))
        hr = base.interpolate(method="time", limit_area="inside").reindex(idx)
        hr["dist_km"] = haversine_km(hr["lat"], hr["lon"], *CENTRAL_PARK)
        # status: last observed status at or before each hour
        st = g["status"].reindex(g.index.union(idx)).ffill().reindex(idx)
        i = hr["dist_km"].idxmin()
        land = g[g["is_landfall"]]
        land_d = haversine_km(land["lat"], land["lon"], *CENTRAL_PARK) if len(land) else np.array([np.inf])
        near = hr[hr["dist_km"] <= TC_MATCH_RADIUS_KM]
        out.append(dict(
            atcf_id=sid, name=g["name"].iloc[0], source=g["source"].iloc[0],
            closest_km=float(hr.loc[i, "dist_km"]), closest_time=i.tz_convert(NY),
            wind_kt_at_closest=float(hr.loc[i, "wind_kt"]), pres_mb_at_closest=float(hr.loc[i, "pres_mb"]),
            status_at_closest=st.loc[i], max_wind_kt=float(g["wind_kt"].max()),
            landfall_within_200km=bool(np.nanmin(land_d) <= 200),
            near_start=near.index.min().tz_convert(NY) if len(near) else pd.NaT,
            near_end=(near.index.max() + pd.Timedelta(hours=1)).tz_convert(NY) if len(near) else pd.NaT))
    s = pd.DataFrame(out)
    s["max_category"] = s["max_wind_kt"].map(saffir_simpson)
    s = s[s["closest_time"] >= pd.Timestamp("2019-01-01", tz=NY)]
    print("TCs with closest approach <= 600 km:")
    print(s[s["closest_km"] <= 600].sort_values("closest_time")[
        ["atcf_id", "name", "closest_km", "closest_time", "status_at_closest", "wind_kt_at_closest"]].to_string())
    return s


# ---------------- observed-weather series ----------------

def load_city_series(zones: pd.DataFrame) -> pd.DataFrame:
    """Hourly (UTC) citywide MRMS rain: max over zones and area-weighted mean."""
    con = duckdb.connect()
    con.register("zones", zones)
    q = """select w.datetime_hour as h, max(w.precip_mm) as city_max_mm,
                  sum(w.precip_mm * z.area_sqmi) / sum(z.area_sqmi) as city_mean_mm
           from read_parquet('%s') w join zones z using (pu_zone_id)
           where w.precip_mm is not null group by 1 order by 1""" % (
        (PROJECT_ROOT / "clean_data" / "weather_zone_hour.parquet").as_posix())
    df = con.sql(q).df()
    df["h"] = pd.to_datetime(df["h"], utc=True)
    print(f"MRMS citywide hourly series: {len(df):,} hours, {df['h'].min()} -> {df['h'].max()}")
    return df.set_index("h")


def load_asos() -> pd.DataFrame:
    a = pd.read_csv(RAW / "weather" / "asos" / "asos_nyc_2019_2026.csv", na_values=["M"], keep_default_na=False)
    a["valid_utc"] = pd.to_datetime(a["valid"]).dt.tz_localize("UTC")      # IEM request used tz=Etc/UTC
    a["hour_utc"] = a["valid_utc"].dt.floor("h")
    for c in ("tmpf", "sknt", "gust", "p01i"):
        a[c] = pd.to_numeric(a[c], errors="coerce")
    a["wind_ms"] = np.fmax(a["gust"], a["sknt"]) * KT_TO_MS
    a["sust_ms"] = a["sknt"] * KT_TO_MS
    a["gust_ms"] = a["gust"] * KT_TO_MS
    a["temp_c"] = (a["tmpf"] - 32) * 5 / 9
    a["precip_mm"] = a["p01i"] * 25.4
    print(f"ASOS rows {len(a):,}; stations {sorted(a['station'].unique())}")
    return a


def load_coops() -> pd.DataFrame:
    def rd(pat, col):
        fs = sorted(glob.glob(str(RAW / "weather" / "coops" / pat)))
        d = pd.concat([pd.read_csv(f) for f in fs], ignore_index=True)
        d.columns = [c.strip() for c in d.columns]
        d["h"] = pd.to_datetime(d["Date Time"]).dt.tz_localize("UTC")       # request used time_zone=gmt
        return d[["h", col]].drop_duplicates("h").set_index("h")
    obs = rd("battery_obs_*.csv", "Water Level")
    pred = rd("battery_pred_*.csv", "Prediction")
    c = obs.join(pred, how="left")
    c["surge_m"] = c["Water Level"] - c["Prediction"]
    return c.rename(columns={"Water Level": "level_m"})


def hours_utc(s: pd.Timestamp, e: pd.Timestamp) -> pd.DatetimeIndex:
    return pd.date_range(s.tz_convert("UTC").floor("h"), e.tz_convert("UTC").ceil("h"), freq="h",
                         tz="UTC", inclusive="left")


def contiguous_run(series: pd.Series, thr: float, peak) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Hours (index = UTC hourly) with value >= thr, contiguous around `peak`; missing hours break the run."""
    ok = (series >= thr).reindex(pd.date_range(series.index.min(), series.index.max(), freq="h"),
                                 fill_value=False)
    if not ok.get(peak, False):
        return peak, peak + pd.Timedelta(hours=1)
    lo = hi = peak
    while ok.get(lo - pd.Timedelta(hours=1), False):
        lo -= pd.Timedelta(hours=1)
    while ok.get(hi + pd.Timedelta(hours=1), False):
        hi += pd.Timedelta(hours=1)
    return lo, hi + pd.Timedelta(hours=1)


def find_observed_window(ev, city, asos, coops) -> dict:
    """Peak hour and observed start/end for one event. Method depends on the hazard (see plan)."""
    s0, e0 = ev["search_start"], ev["search_end"]
    pad = pd.Timedelta(hours=ev["search_pad_h"])
    lo, hi = (s0 - pad).tz_convert("UTC").floor("h"), (e0 + pad).tz_convert("UTC").ceil("h")
    res = dict(peak_hour=pd.NaT, start_obs=pd.NaT, end_obs=pd.NaT, obs_method="none")

    def wind_run():
        """ASOS (LGA/JFK) hourly max(gust, sustained) run >= WIND_RUN_THRESHOLD_MS in the search region."""
        w = asos[asos["station"].isin(ASOS_GUST_STATIONS) & (asos["hour_utc"] >= lo) & (asos["hour_utc"] < hi)]
        h = w.groupby("hour_utc")["wind_ms"].max().dropna()
        if h.empty:
            return None
        pk = h.idxmax()
        if h.max() < WIND_RUN_THRESHOLD_MS:
            return dict(peak=pk, a=None, b=None)
        a, b = contiguous_run(h, WIND_RUN_THRESHOLD_MS, pk)
        return dict(peak=pk, a=a, b=b)

    def rain():
        c = city.loc[(city.index >= lo) & (city.index < hi), "city_max_mm"]
        if c.empty or c.max() < RAIN_RUN_THRESHOLD_MM:
            return False
        pk = c.idxmax()
        a, b = contiguous_run(c, RAIN_RUN_THRESHOLD_MM, pk)
        res.update(peak_hour=pk.tz_convert(NY), start_obs=a.tz_convert(NY), end_obs=b.tz_convert(NY),
                   obs_method="mrms_rain_run")
        return True

    def gust():
        r = wind_run()
        if r is None:
            return False
        if r["a"] is not None:
            res.update(peak_hour=r["peak"].tz_convert(NY), start_obs=r["a"].tz_convert(NY),
                       end_obs=r["b"].tz_convert(NY), obs_method="asos_wind_run")
        else:
            res.update(peak_hour=r["peak"].tz_convert(NY), obs_method="asos_gust_peak_ncei_window")
        return True

    def hull_with_wind():
        """Tropical cyclones: rain and wind peak at different times (Isaias). Extend the rain run to a
        wind run that overlaps it or starts/ends within SEARCH_PAD_HOURS of it."""
        r = wind_run()
        if r is None or r["a"] is None:
            return
        near = pd.Timedelta(hours=SEARCH_PAD_HOURS)
        a0, b0 = res["start_obs"].tz_convert("UTC"), res["end_obs"].tz_convert("UTC")
        if r["a"] <= b0 + near and r["b"] >= a0 - near:
            res.update(start_obs=min(a0, r["a"]).tz_convert(NY), end_obs=max(b0, r["b"]).tz_convert(NY),
                       obs_method="mrms_rain_run+asos_wind_run")

    def temp(sign):
        w = asos[(asos["hour_utc"] >= lo) & (asos["hour_utc"] < hi)].groupby("hour_utc")["temp_c"].mean().dropna()
        if w.empty:
            return False
        pk = w.idxmax() if sign > 0 else w.idxmin()
        res.update(peak_hour=pk.tz_convert(NY), obs_method="asos_temp_peak_ncei_window")
        return True

    def surge():
        c = coops.loc[(coops.index >= lo) & (coops.index < hi), "surge_m"].dropna()
        if c.empty:
            return False
        res.update(peak_hour=c.idxmax().tz_convert(NY), obs_method="coops_surge_peak_ncei_window")
        return True

    p = ev["event_type_primary"]
    if ev["is_tropical"]:
        ok = rain()
        if ok:
            hull_with_wind()
        else:
            ok = gust()
    elif ev["hazard_rain"]:
        ok = rain() or gust()
    elif p == "heat":
        ok = temp(+1)
    elif p == "cold":
        ok = temp(-1)
    elif p == "coastal_flood":
        ok = surge() or gust()
    else:
        ok = gust() or rain()
    # A non-tropical observed run that lies wholly outside the NCEI window is some other weather: drop the
    # run (the NCEI window is used) and keep the peak only if it falls inside the NCEI window.
    if not ev["is_tropical"] and pd.notna(res["start_obs"]):
        if res["start_obs"] >= hour_ceil(e0) or res["end_obs"] <= hour_floor(s0):
            res.update(start_obs=pd.NaT, end_obs=pd.NaT, obs_method=res["obs_method"] + "_outside_ncei_window")
            if not (hour_floor(s0) <= res["peak_hour"] < hour_ceil(e0)):
                res["peak_hour"] = pd.NaT
    return res


# ---------------- main build ----------------

def main() -> None:
    selftest()
    zones = load_zones()
    ncei, cov_end = load_ncei()
    fat = load_fatalities(ncei)
    ep = cluster_events(ncei)
    tr = load_tracks()
    ts = summarize_tracks(tr)
    ep = merge_clusters_by_tc(ep, ts)
    ncei = ncei.merge(ep[["EPISODE_ID", "cluster"]], on="EPISODE_ID", how="left")
    ncei["primary"] = ncei["EVENT_TYPE"].map(TYPE_PRIMARY).fillna("other")

    # ---- aggregate NCEI rows to events ----
    def agg_cluster(g: pd.DataFrame) -> pd.Series:
        types = set(g["EVENT_TYPE"])
        prim = min(set(g["primary"]), key=PRIMARY_PRIORITY.index)
        return pd.Series(dict(
            start_datetime_ncei=g["begin_dt"].min(), end_datetime_ncei=g["end_dt"].max(),
            event_type_primary=prim, ncei_event_types=";".join(sorted(types)),
            ncei_episode_ids=";".join(sorted(set(g["EPISODE_ID"]))), n_ncei_records=len(g),
            hazard_rain=bool(types & TYPE_RAIN), hazard_wind=bool(types & TYPE_WIND),
            hazard_surge=bool(types & TYPE_SURGE), hazard_tornado=bool(types & TYPE_TORNADO),
            hazard_snow=bool(types & TYPE_SNOW), hazard_heat=bool(types & TYPE_HEAT),
            hazard_cold=bool(types & TYPE_COLD),
            deaths_direct=int(g["DEATHS_DIRECT"].sum()), deaths_indirect=int(g["DEATHS_INDIRECT"].sum()),
            injuries_direct=int(g["INJURIES_DIRECT"].sum()), injuries_indirect=int(g["INJURIES_INDIRECT"].sum()),
            damage_property_usd=float(g["damage_property_usd"].sum()),
            damage_crops_usd=float(g["damage_crops_usd"].sum()),
            event_ids_ncei=";".join(g["EVENT_ID"])))
    ev = ncei.groupby("cluster").apply(agg_cluster, include_groups=False).reset_index()
    ev["is_tropical"] = False
    for c in ("atcf_id", "tc_name", "tc_status_at_closest", "tc_track_source", "tc_closest_time",
              "tc_lifetime_max_category"):
        ev[c] = None
    for c in ("tc_wind_kt_at_closest", "tc_pressure_mb_at_closest", "tc_closest_km", "tc_lifetime_max_wind_kt"):
        ev[c] = np.nan
    ev["tc_landfall_within_200km"] = pd.array([pd.NA] * len(ev), dtype="boolean")
    ev["track_start"] = pd.NaT
    ev["track_end"] = pd.NaT
    ev["tc_candidates"] = ""

    # ---- TC matching ----
    # A storm matches an NCEI event whose window overlaps the storm's interval: closest approach +- 24h, or,
    # for storms within TC_ONLY_RADIUS_KM, the whole +-500 km track window (Henri's closest approach, as a
    # drifting low, is a day after its rain). Several candidates -> nearest in time to closest approach.
    pad = pd.Timedelta(hours=TC_MATCH_TIME_PAD_HOURS)
    claims = {}     # event index -> list of (closest_km, storm row index)
    for si, s in ts[ts["closest_km"] <= TC_MATCH_RADIUS_KM].iterrows():
        lo, hi = s["closest_time"] - pad, s["closest_time"] + pad
        if s["closest_km"] <= TC_ONLY_RADIUS_KM:
            lo, hi = min(lo, s["near_start"]), max(hi, s["near_end"])
        cand = np.where((ev["start_datetime_ncei"] < hi) & (ev["end_datetime_ncei"] > lo))[0]
        if len(cand):
            # nearest in time to the event window, ties -> more NCEI records
            mid = ev.loc[cand, "start_datetime_ncei"] + (ev.loc[cand, "end_datetime_ncei"]
                                                         - ev.loc[cand, "start_datetime_ncei"]) / 2
            best = cand[np.argmin(np.abs((mid - s["closest_time"]).dt.total_seconds().values))]
            claims.setdefault(best, []).append((s["closest_km"], si))
    matched_storms = set()
    for i, lst in claims.items():
        lst.sort()
        si = lst[0][1]
        matched_storms.add(si)
        ev.at[i, "tc_candidates"] = ";".join(ts.loc[j, "atcf_id"] for _, j in lst)
        _apply_tc(ev, i, ts.loc[si])

    # ---- TC-only rows ----
    extra = []
    for si, s in ts[(ts["closest_km"] <= TC_ONLY_RADIUS_KM) & (~ts.index.isin(matched_storms))].iterrows():
        r = {c: None for c in ev.columns}
        r.update(cluster=-1 - len(extra), event_type_primary="tropical_cyclone", ncei_event_types="",
                 ncei_episode_ids="", n_ncei_records=0, hazard_rain=True, hazard_wind=True, hazard_surge=False,
                 hazard_tornado=False, hazard_snow=False, hazard_heat=False, hazard_cold=False,
                 deaths_direct=0, deaths_indirect=0, injuries_direct=0, injuries_indirect=0,
                 damage_property_usd=0.0, damage_crops_usd=0.0, event_ids_ncei="", is_tropical=False,
                 start_datetime_ncei=pd.NaT, end_datetime_ncei=pd.NaT, tc_candidates=s["atcf_id"])
        extra.append(r)
    if extra:
        ev = pd.concat([ev, pd.DataFrame(extra)], ignore_index=True)
        for k, (si, s) in enumerate(ts[(ts["closest_km"] <= TC_ONLY_RADIUS_KM)
                                       & (~ts.index.isin(matched_storms))].iterrows()):
            _apply_tc(ev, len(ev) - len(extra) + k, s)
    for c in ("deaths_direct", "deaths_indirect", "injuries_direct", "injuries_indirect", "n_ncei_records"):
        ev[c] = ev[c].astype(int)
    for c in ("start_datetime_ncei", "end_datetime_ncei", "track_start", "track_end"):
        ev[c] = pd.to_datetime(ev[c], utc=True).dt.tz_convert(NY)
    print(f"events: {len(ev)} ({len(extra)} TC-only); tropical: {int(ev['is_tropical'].sum())}")

    # ---- observed windows ----
    # Search region: tropical cyclones use the union of the NCEI window and the +-500 km track window
    # (Henri's heaviest rain preceded its NCEI records by ~10h); rain events NCEI +-12h; the rest NCEI +-3h.
    ev["search_start"] = ev[["start_datetime_ncei", "track_start"]].min(axis=1)
    ev["search_end"] = ev[["end_datetime_ncei", "track_end"]].max(axis=1)
    nontrop = ~ev["is_tropical"]
    ev.loc[nontrop, "search_start"] = ev.loc[nontrop, "start_datetime_ncei"]
    ev.loc[nontrop, "search_end"] = ev.loc[nontrop, "end_datetime_ncei"]
    ev["search_pad_h"] = np.where(ev["is_tropical"], 0, np.where(ev["hazard_rain"], SEARCH_PAD_HOURS, 3))
    city = load_city_series(zones)
    asos = load_asos()
    coops = load_coops()
    obs = [find_observed_window(r, city, asos, coops) for _, r in ev.iterrows()]
    obs = pd.DataFrame(obs)
    for c in ("peak_hour", "start_obs", "end_obs"):
        ev[c] = pd.to_datetime(obs[c], utc=True).dt.tz_convert(NY)
    ev["obs_method"] = obs["obs_method"]
    ev["start_datetime_obs"] = ev["start_obs"]
    ev["end_datetime_obs"] = ev["end_obs"]
    src = np.where(ev["start_obs"].notna(), ev["obs_method"],
                   np.where(ev["start_datetime_ncei"].notna(), "ncei_window", "tc_track_window"))
    ev["window_source"] = src
    ev["start_datetime"] = ev["start_obs"].fillna(ev["start_datetime_ncei"]).fillna(ev["track_start"])
    ev["end_datetime"] = ev["end_obs"].fillna(ev["end_datetime_ncei"]).fillna(ev["track_end"])
    ev["peak_hour"] = ev["peak_hour"].fillna(ev["start_datetime"].map(hour_floor))
    ev = ev.sort_values("start_datetime").reset_index(drop=True)
    ev["start_date"] = ev["start_datetime"].dt.date
    ev["end_date"] = (ev["end_datetime"] - pd.Timedelta(minutes=1)).dt.date
    ev["duration_hours"] = (ev["end_datetime"] - ev["start_datetime"]).dt.total_seconds() / 3600
    ev["day_of_week_start"] = ev["start_datetime"].dt.day_name()
    ev["event_id"] = [f"nyc_{d:%Y_%m%d}_{k:02d}" for d, k in
                      zip(ev["start_date"], ev.groupby("start_date").cumcount() + 1)]
    ev["start_date"] = pd.to_datetime(ev["start_date"]).dt.date
    assert ev["event_id"].is_unique

    # names
    ev["event_name"] = [n if (t and isinstance(n, str) and n) else f"{d} {p}"
                        for n, t, d, p in zip(ev["tc_name"], ev["is_tropical"], ev["start_date"],
                                              ev["event_type_primary"])]
    ev["name_source"] = np.where(ev["is_tropical"], ev["tc_track_source"].fillna("NHC"), "date+primary_hazard")
    ev["is_significant"] = False   # set after attributes

    # ---- attributes ----
    attach_weather(ev, zones, asos, coops)
    attach_impacts(ev, ncei, fat, zones)
    attach_nws(ev)
    attach_fema(ev)
    attach_misc(ev, cov_end)

    write_outputs(ev, ncei, zones)


def _apply_tc(ev: pd.DataFrame, i: int, s: pd.Series) -> None:
    ev.at[i, "is_tropical"] = True
    ev.at[i, "atcf_id"] = s["atcf_id"]
    ev.at[i, "tc_name"] = s["name"]
    ev.at[i, "tc_status_at_closest"] = s["status_at_closest"]
    ev.at[i, "tc_wind_kt_at_closest"] = s["wind_kt_at_closest"]
    ev.at[i, "tc_pressure_mb_at_closest"] = s["pres_mb_at_closest"]
    ev.at[i, "tc_closest_km"] = s["closest_km"]
    ev.at[i, "tc_closest_time"] = s["closest_time"]
    ev.at[i, "tc_lifetime_max_wind_kt"] = s["max_wind_kt"]
    ev.at[i, "tc_lifetime_max_category"] = s["max_category"]
    ev.at[i, "tc_landfall_within_200km"] = s["landfall_within_200km"]
    ev.at[i, "tc_track_source"] = s["source"]
    ev.at[i, "track_start"] = s["near_start"]
    ev.at[i, "track_end"] = s["near_end"]
    ev.at[i, "hazard_rain"] = True
    ev.at[i, "hazard_wind"] = True
    ev.at[i, "event_type_primary"] = "tropical_cyclone"


STATE: dict = {}    # side tables shared with write_outputs (borough-level pieces)


def _in_dates(d: pd.Series, a: date, b: date) -> pd.Series:
    return (d >= a) & (d <= b)


def attach_weather(ev, zones, asos, coops) -> None:
    # ---- GHCN-Daily (local calendar dates) ----
    g = pd.read_csv(RAW / "weather" / "ghcnd" / "ghcnd_nyc_stations_2019_today.csv")
    g["date"] = pd.to_datetime(g["DATE"]).dt.date
    cols = {k: [] for k in ("rain_total_mm_knyc", "rain_total_mm_max_station", "temp_max_c", "temp_min_c",
                            "snowfall_mm")}
    for _, r in ev.iterrows():
        w = g[_in_dates(g["date"], r["start_date"], r["end_date"])]
        cp = w[w["STATION"] == GHCN_CENTRAL_PARK]
        cols["rain_total_mm_knyc"].append(cp["PRCP"].sum(min_count=1))
        cols["rain_total_mm_max_station"].append(w.groupby("STATION")["PRCP"].sum(min_count=1).max())
        cols["temp_max_c"].append(cp["TMAX"].max())
        cols["temp_min_c"].append(cp["TMIN"].min())
        cols["snowfall_mm"].append(cp["SNOW"].sum(min_count=1))
    for k, v in cols.items():
        ev[k] = v

    # ---- ASOS (UTC hours) and CO-OPS ----
    out = {k: [] for k in ("rain_max_1h_mm_asos", "wind_max_sustained_ms", "gust_max_ms", "gust_station",
                           "water_level_max_m_mhhw", "surge_max_m")}
    for _, r in ev.iterrows():
        h = hours_utc(r["start_datetime"], r["end_datetime"])
        w = asos[asos["hour_utc"].isin(h)]
        wg = w[w["station"].isin(ASOS_GUST_STATIONS)]
        out["rain_max_1h_mm_asos"].append(w["precip_mm"].max())
        out["wind_max_sustained_ms"].append(wg["sust_ms"].max())
        gm = wg["gust_ms"].max()
        out["gust_max_ms"].append(gm)
        out["gust_station"].append(wg.loc[wg["gust_ms"].idxmax(), "station"] if wg["gust_ms"].notna().any() else None)
        c = coops[(coops.index >= h.min() - pd.Timedelta(hours=6)) & (coops.index <= h.max() + pd.Timedelta(hours=6))]
        out["water_level_max_m_mhhw"].append(c["level_m"].max())
        out["surge_max_m"].append(c["surge_m"].max())
    for k, v in out.items():
        ev[k] = v

    # ---- MRMS zonal totals over the event window (area-weighted to the city) ----
    hrs = pd.concat([pd.DataFrame({"event_id": r["event_id"], "h": hours_utc(r["start_datetime"], r["end_datetime"])})
                     for _, r in ev.iterrows()], ignore_index=True)
    con = duckdb.connect()
    con.register("hrs", hrs)
    con.register("zones", zones)
    q = """select e.event_id, w.pu_zone_id, sum(w.precip_mm) as tot_mm, max(w.precip_mm) as max1h_mm
           from read_parquet('%s') w join hrs e on w.datetime_hour = e.h
           where w.pu_zone_id in (select pu_zone_id from zones)
           group by 1, 2""" % ((PROJECT_ROOT / "clean_data" / "weather_zone_hour.parquet").as_posix())
    z = con.sql(q).df().merge(zones, on="pu_zone_id")
    STATE["mrms_zone"] = z
    rows = {}
    for eid, d in z.groupby("event_id"):
        rows[eid] = dict(
            mrms_rain_city_mean_mm=float((d["tot_mm"] * d["area_sqmi"]).sum() / d["area_sqmi"].sum()),
            mrms_rain_zone_max_mm=float(d["tot_mm"].max()), mrms_rain_max_1h_zone_mm=float(d["max1h_mm"].max()),
            mrms_share_zones_over_50mm=float((d["tot_mm"] > 50).mean()))
    m = pd.DataFrame.from_dict(rows, orient="index")
    for c in ("mrms_rain_city_mean_mm", "mrms_rain_zone_max_mm", "mrms_rain_max_1h_zone_mm",
              "mrms_share_zones_over_50mm"):
        ev[c] = ev["event_id"].map(m[c]) if len(m) else np.nan
    print(f"MRMS metrics for {len(m)}/{len(ev)} events (rest outside weather-panel coverage)")


def attach_impacts(ev, ncei, fat, zones) -> None:
    # fatality location counts (fatality file joins to details on EVENT_ID)
    f = fat.merge(ncei[["EVENT_ID", "cluster"]].drop_duplicates("EVENT_ID"), on="EVENT_ID", how="left")
    veh = f[f["FATALITY_LOCATION"] == "Vehicle/Towed Trailer"].groupby("cluster").size()
    home = f[f["FATALITY_LOCATION"].isin(["Permanent Home", "Mobile/Trailer Home"])].groupby("cluster").size()
    ev["deaths_in_vehicle"] = ev["cluster"].map(veh).fillna(0).astype(int)
    ev["deaths_in_home"] = ev["cluster"].map(home).fillna(0).astype(int)

    # NFIP claims (county-level, dateOfLoss in the event dates)
    n = pd.DataFrame(json.load(open(RAW / "disasters" / "openfema" / "nfip_claims_nyc.json", encoding="utf-8")))
    n["date"] = pd.to_datetime(n["dateOfLoss"]).dt.date
    for c in ("netBuildingPaymentAmount", "netContentsPaymentAmount", "netIccPaymentAmount"):
        n[c] = pd.to_numeric(n[c], errors="coerce").fillna(0.0)
    n["paid"] = n["netBuildingPaymentAmount"] + n["netContentsPaymentAmount"] + n["netIccPaymentAmount"]
    n["borough"] = n["countyCode"].map(COUNTY_FIPS_BOROUGH)
    cnt, paid, bor = [], [], []
    for _, r in ev.iterrows():
        w = n[_in_dates(n["date"], r["start_date"], r["end_date"])]
        cnt.append(len(w))
        paid.append(float(w["paid"].sum()))
        b = w.groupby("borough").agg(nfip_claims_n=("paid", "size"), nfip_paid_usd=("paid", "sum")).reset_index()
        b["event_id"] = r["event_id"]
        bor.append(b)
    ev["nfip_claims_n"], ev["nfip_paid_usd"] = cnt, paid
    STATE["nfip_borough"] = pd.concat(bor, ignore_index=True)

    # NYC 311 flooding complaints in [start, end + 24h)  (complaints lag the rain)
    c3 = pd.read_csv(RAW / "flooding" / "nyc311" / "nyc311_flooding_2019_today.csv", usecols=["created_date", "borough"])
    t = pd.to_datetime(c3["created_date"]).dt.tz_localize(NY, ambiguous="NaT", nonexistent="shift_forward")
    c3 = pd.DataFrame({"t": t, "borough": c3["borough"].map(BOROUGH_311)}).dropna(subset=["t", "borough"])
    n311, b311 = [], []
    for _, r in ev.iterrows():
        w = c3[(c3["t"] >= r["start_datetime"]) & (c3["t"] < r["end_datetime"] + pd.Timedelta(hours=24))]
        n311.append(len(w))
        b = w.groupby("borough").size().rename("n_flood_311").reset_index()
        b["event_id"] = r["event_id"]
        b311.append(b)
    ev["n_flood_311"] = n311
    STATE["n311_borough"] = pd.concat(b311, ignore_index=True)

    # CPI-U deflator to CPI_BASE_YEAR dollars (monthly, by event start month)
    cpi = pd.read_csv(RAW / "disasters" / "cpi" / "CPIAUCSL.csv")
    cpi.columns = ["date", "cpi"]
    cpi["date"] = pd.to_datetime(cpi["date"])
    base = cpi.loc[cpi["date"].dt.year == CPI_BASE_YEAR, "cpi"].mean()
    cpi_m = cpi.set_index(cpi["date"].dt.to_period("M"))["cpi"]
    fac = ev["start_datetime"].dt.tz_localize(None).dt.to_period("M").map(cpi_m).rdiv(base)
    ev["damage_property_usd_2024"] = ev["damage_property_usd"] * fac


def attach_nws(ev) -> None:
    rows = []
    for f in sorted(glob.glob(str(RAW / "disasters" / "nws_vtec" / "vtec_*.json"))):
        rows += json.load(open(f, encoding="utf-8")).get("events", [])
    v = pd.DataFrame(rows)
    v["issue"] = pd.to_datetime(v["issue"], utc=True)
    v["expire"] = pd.to_datetime(v["expire"], utc=True)
    v["yr"] = v["issue"].dt.year
    v = v.drop_duplicates(["wfo", "phenomena", "significance", "eventid", "yr"])
    v["code"] = v["phenomena"] + "." + v["significance"]
    print(f"VTEC products (deduped across UGCs): {len(v):,}")
    res = []
    for _, r in ev.iterrows():
        ph = set()
        for hz, flag in (("rain", r["hazard_rain"]), ("wind", r["hazard_wind"]), ("surge", r["hazard_surge"]),
                         ("tornado", r["hazard_tornado"]), ("snow", r["hazard_snow"]), ("heat", r["hazard_heat"]),
                         ("cold", r["hazard_cold"]), ("tropical", r["is_tropical"])):
            if flag:
                ph |= HAZARD_PHEN[hz]
        s, e = r["start_datetime"], r["end_datetime"]
        # watches upgraded to warnings before the event began still count: allow expiry up to 24h before start
        w = v[v["phenomena"].isin(ph) & (v["issue"] >= s - pd.Timedelta(hours=PRE_MAX_HOURS)) & (v["issue"] <= e)
              & (v["expire"] > s - pd.Timedelta(hours=24))]
        fw = w.loc[w["significance"] == "A", "issue"].min()
        fn = w.loc[w["significance"] == "W", "issue"].min()
        first = min([x for x in (fw, fn) if pd.notna(x)], default=pd.NaT)
        res.append(dict(first_watch_issued=fw, first_warning_issued=fn,
                        nws_products=";".join(sorted(set(w["code"]))),
                        warning_lead_hours=(s - first).total_seconds() / 3600 if pd.notna(first) else np.nan))
    r = pd.DataFrame(res)
    for c in ("first_watch_issued", "first_warning_issued"):
        ev[c] = pd.to_datetime(r[c], utc=True).dt.tz_convert(NY)
    ev["nws_products"] = r["nws_products"]
    ev["warning_lead_hours"] = r["warning_lead_hours"]


def attach_fema(ev) -> None:
    d = pd.DataFrame(json.load(open(RAW / "disasters" / "openfema" / "disaster_declarations_ny.json", encoding="utf-8")))
    d = d[d["designatedArea"].isin(COUNTY_NAME_BOROUGH)].copy()
    d["borough"] = d["designatedArea"].map(COUNTY_NAME_BOROUGH)
    for c in ("incidentBeginDate", "incidentEndDate", "declarationDate"):
        d[c] = pd.to_datetime(d[c]).dt.tz_localize(None)       # FEMA stamps calendar dates at 00:00Z -> dates
    d["ia"] = d["iaProgramDeclared"].astype(bool) | d["ihProgramDeclared"].astype(bool)
    dis = d.groupby("disasterNumber").agg(
        dtype=("declarationType", "first"), title=("declarationTitle", "first"), decl=("declarationDate", "min"),
        begin=("incidentBeginDate", "min"), end=("incidentEndDate", "max"), ia=("ia", "any"),
        pa=("paProgramDeclared", "any"), hm=("hmProgramDeclared", "any"),
        counties=("designatedArea", lambda s: ";".join(sorted(set(s))))).reset_index()
    print("FEMA NYC-county declarations since 2019:")
    print(dis[["disasterNumber", "dtype", "title", "begin", "end"]].to_string())

    # IHP (owners + renters, zip-level) and PA (project-level), NYC counties only
    ihp = pd.concat([pd.DataFrame(json.load(open(RAW / "disasters" / "openfema" / f, encoding="utf-8")))
                     for f in ("ihp_owners_ny.json", "ihp_renters_ny.json")], ignore_index=True)
    ihp = ihp[ihp["county"].isin(COUNTY_NAME_BOROUGH)]
    ihp_by = pd.to_numeric(ihp["totalApprovedIhpAmount"], errors="coerce").groupby(ihp["disasterNumber"]).sum()
    pa = pd.DataFrame(json.load(open(RAW / "disasters" / "openfema" / "pa_projects_ny.json", encoding="utf-8")))
    # PA countyCode is not zero-padded ('5', '47', ...); NY County totals include MTA/agency projects
    pa = pa[pa["countyCode"].astype(str).str.lstrip("0").isin(["5", "47", "61", "81", "85"])]
    pa_by = pd.to_numeric(pa["federalShareObligated"], errors="coerce").groupby(pa["disasterNumber"]).sum()

    pad = pd.Timedelta(hours=12)
    matched = {}
    for i, r in ev.iterrows():
        s, e = r["start_datetime"].tz_localize(None), r["end_datetime"].tz_localize(None)
        hit = dis[(dis["begin"] <= e + pad) & (dis["end"] + pd.Timedelta(days=1) >= s - pad)]
        matched[i] = hit
    n_events_per_dis = pd.Series([n for h in matched.values() for n in h["disasterNumber"]]).value_counts()
    out = {k: [] for k in ("fema_declared", "fema_disaster_numbers", "fema_declaration_types", "fema_declaration_date",
                           "fema_incident_begin", "fema_incident_end", "fema_title", "fema_ia_declared",
                           "fema_pa_declared", "fema_hm_declared", "fema_nyc_counties", "fema_ihp_usd",
                           "fema_pa_obligated_usd", "fema_dollars_shared")}
    fema_bor = {}
    for i, r in ev.iterrows():
        h = matched[i]
        out["fema_declared"].append(len(h) > 0)
        out["fema_disaster_numbers"].append(";".join(map(str, sorted(h["disasterNumber"]))))
        out["fema_declaration_types"].append(";".join(sorted(set(h["dtype"]))))
        out["fema_declaration_date"].append(h["decl"].min().date() if len(h) else None)
        out["fema_incident_begin"].append(h["begin"].min().date() if len(h) else None)
        out["fema_incident_end"].append(h["end"].max().date() if len(h) else None)
        out["fema_title"].append(" | ".join(dict.fromkeys(h["title"])) if len(h) else "")
        out["fema_ia_declared"].append(bool(h["ia"].any()))
        out["fema_pa_declared"].append(bool(h["pa"].any()))
        out["fema_hm_declared"].append(bool(h["hm"].any()))
        out["fema_nyc_counties"].append(";".join(sorted(set(";".join(h["counties"]).split(";")) - {""})))
        out["fema_ihp_usd"].append(float(sum(ihp_by.get(n, 0.0) for n in h["disasterNumber"])))
        out["fema_pa_obligated_usd"].append(float(sum(pa_by.get(n, 0.0) for n in h["disasterNumber"])))
        out["fema_dollars_shared"].append(bool(any(n_events_per_dis.get(n, 0) > 1 for n in h["disasterNumber"])))
        fema_bor[r["event_id"]] = set(d[d["disasterNumber"].isin(h["disasterNumber"])]["borough"])
    for k, v in out.items():
        ev[k] = v
    STATE["fema_borough"] = fema_bor


def attach_misc(ev, cov_end) -> None:
    from pandas.tseries.holiday import USFederalHolidayCalendar
    hol = USFederalHolidayCalendar().holidays("2018-12-01", "2027-12-31").date
    hol = set(hol)
    ev["holiday_overlap"] = [any(d.date() in hol for d in pd.date_range(r["start_date"], r["end_date"]))
                             for _, r in ev.iterrows()]
    months = sorted(Path(p).stem.split("_")[-1] for p in glob.glob(str(RAW / "hvfhv" / "fhvhv_tripdata_*.parquet")))
    hv0 = pd.Timestamp(months[0] + "-01", tz=NY)
    hv1 = pd.Timestamp(months[-1] + "-01", tz=NY) + pd.offsets.MonthBegin(1)
    print(f"HVFHV coverage: {hv0} -> {hv1}")
    ev["in_hvfhv_coverage"] = (ev["start_datetime"] >= hv0) & (ev["end_datetime"] <= hv1)
    ev["ncei_coverage"] = ev["start_datetime"] < cov_end

    # overlap on the padded (pre/post) windows that the hourly lookup uses
    first_wow = ev[["first_watch_issued", "first_warning_issued"]].min(axis=1)
    pb = [phase_bounds(r["start_datetime"], r["end_datetime"], first_wow[i]) for i, r in ev.iterrows()]
    ev["pre_start"], ev["post_end"] = [p[0] for p in pb], [p[1] for p in pb]
    ov = []
    for i, r in ev.iterrows():
        m = (ev["pre_start"] < r["post_end"]) & (ev["post_end"] > r["pre_start"]) & (ev.index != i)
        ov.append(";".join(ev.loc[m, "event_id"]))
    ev["overlapping_event_ids"] = ov

    # manual (tropical events only; optional file)
    man_path = RAW / "disasters" / "manual" / "nyc_disaster_manual.csv"
    for c in ("nyc_state_of_emergency", "nyc_travel_ban", "flash_flood_emergency"):
        ev[c] = pd.array([pd.NA] * len(ev), dtype="boolean")
    ev["manual_source_urls"] = ""
    ev["nhc_tcr_url"] = ""
    if man_path.exists():
        man = pd.read_csv(man_path).set_index("event_id")
        for i, r in ev.iterrows():
            if r["is_tropical"] and r["event_id"] in man.index:
                for c in man.columns:
                    if c in ev.columns:
                        ev.at[i, c] = man.loc[r["event_id"], c]
        print(f"manual entries applied from {man_path.name}")
    else:
        print("no manual file (raw_data/disasters/manual/nyc_disaster_manual.csv): manual columns left NA")

    ev["is_significant"] = ((ev["deaths_direct"] + ev["deaths_indirect"] + ev["injuries_direct"]
                            + ev["injuries_indirect"]) > 0) | (ev["damage_property_usd"] > 0) | ev["fema_declared"] \
        | ev["first_warning_issued"].notna()

    # no NCEI data after coverage ends -> impact counts are unknown, not zero
    for c in ("deaths_direct", "deaths_indirect", "injuries_direct", "injuries_indirect", "deaths_in_vehicle",
              "deaths_in_home"):
        ev[c] = ev[c].astype("Int64").where(ev["ncei_coverage"], pd.NA)
    for c in ("damage_property_usd", "damage_crops_usd", "damage_property_usd_2024"):
        ev[c] = ev[c].where(ev["ncei_coverage"], np.nan)

    ev["sources"] = ("NCEI Storm Events; NHC HURDAT2/IBTrACS; NOAA MRMS; IEM ASOS + VTEC; NCEI GHCN-Daily; "
                     "NOAA CO-OPS; OpenFEMA; NYC 311; FRED CPIAUCSL")
    notes, status = [], []
    for _, r in ev.iterrows():
        n = []
        if ";" in str(r["tc_candidates"]):
            n.append(f"multiple TC candidates: {r['tc_candidates']}")
        if r["is_tropical"] and r["n_ncei_records"] == 0:
            n.append("TC-only row (no NYC Storm Events record)")
        if r["window_source"] == "tc_track_window":
            n.append("TC with no observed rain/wind run: window = +-500 km track window")
        if r["duration_hours"] > LONG_EVENT_HOURS:
            n.append(f"duration {r['duration_hours']:.0f}h > {LONG_EVENT_HOURS}h")
        if pd.isna(r["mrms_rain_city_mean_mm"]):
            n.append("no MRMS coverage")
        if r["fema_dollars_shared"]:
            n.append("FEMA disaster shared by several events (dollars not split)")
        if pd.notna(r["start_datetime_ncei"]) and pd.notna(r["start_datetime_obs"]) and \
                (r["start_datetime_obs"] > r["end_datetime_ncei"] or r["end_datetime_obs"] < r["start_datetime_ncei"]):
            n.append("observed window does not overlap NCEI window")
        notes.append("; ".join(n))
        status.append("check" if n else "auto")
    ev["notes"], ev["review_status"] = notes, status


COLUMNS = [  # (name, definition, unit/type, source)
    ("event_id", "Unique event id nyc_YYYY_MMDD_NN (start date local, counter)", "string", "built"),
    ("event_name", "NHC/IBTrACS storm name for TCs, else 'YYYY-MM-DD <primary hazard>'", "string", "HURDAT2/IBTrACS; built"),
    ("name_source", "Where event_name came from", "string", "built"),
    ("event_type_primary", "tropical_cyclone, tornado, flash_flood, coastal_flood, winter_storm, wind, severe_thunderstorm, heat, cold, other (priority order)", "category", "NCEI EVENT_TYPE; built"),
    ("hazard_rain", "Any rain/flood NCEI type, or a tropical cyclone", "bool", "NCEI; built"),
    ("hazard_wind", "Any wind NCEI type, or a tropical cyclone", "bool", "NCEI; built"),
    ("hazard_surge", "Coastal Flood / Storm Surge/Tide record", "bool", "NCEI"),
    ("hazard_tornado", "Tornado / funnel / waterspout record", "bool", "NCEI"),
    ("hazard_snow", "Snow / winter / ice record", "bool", "NCEI"),
    ("hazard_heat", "Heat / Excessive Heat record", "bool", "NCEI"),
    ("hazard_cold", "Cold / wind chill / freeze record", "bool", "NCEI"),
    ("ncei_event_types", "Distinct NCEI EVENT_TYPE values, ';'-joined", "string", "NCEI"),
    ("ncei_episode_ids", "NCEI EPISODE_IDs merged into the event, ';'-joined", "string", "NCEI"),
    ("n_ncei_records", "Number of NYC Storm Events detail rows in the event (0 = TC-only row)", "count", "NCEI"),
    ("is_tropical", "Matched to an NHC/IBTrACS tropical cyclone track", "bool", "HURDAT2/IBTrACS"),
    ("is_significant", "Any death/injury, property damage > 0, FEMA declaration, or NWS warning", "bool", "built"),
    ("atcf_id", "ATCF storm id (e.g. AL092021)", "string", "HURDAT2/IBTrACS"),
    ("tc_status_at_closest", "Last reported status at closest approach (HU/TS/TD/EX/LO/SS...); EX = remnants", "string", "HURDAT2/IBTrACS"),
    ("tc_wind_kt_at_closest", "Max sustained wind at closest approach (hourly-interpolated)", "knots", "HURDAT2/IBTrACS"),
    ("tc_pressure_mb_at_closest", "Minimum central pressure at closest approach", "mb", "HURDAT2/IBTrACS"),
    ("tc_closest_km", "Closest approach to Central Park (40.7812N, 73.9665W), track interpolated to hourly", "km", "built"),
    ("tc_closest_time", "Time of closest approach", "datetime NY", "built"),
    ("tc_lifetime_max_wind_kt", "Lifetime max wind (since 2019 track points)", "knots", "HURDAT2/IBTrACS"),
    ("tc_lifetime_max_category", "Saffir-Simpson category at lifetime max wind (TD/TS/Cat 1-5)", "string", "built"),
    ("tc_landfall_within_200km", "A landfall-flagged ('L') track point within 200 km of Central Park", "bool", "HURDAT2/IBTrACS"),
    ("tc_track_source", "HURDAT2 (final best track) or IBTrACS-provisional", "string", "built"),
    ("nhc_tcr_url", "NHC Tropical Cyclone Report URL (manual file only)", "string", "manual"),
    ("start_datetime", "Event start = observed-weather start when available, else NCEI, else TC track window", "datetime NY", "built"),
    ("end_datetime", "Event end (exclusive), same precedence as start", "datetime NY", "built"),
    ("start_datetime_ncei", "Earliest NCEI NYC record begin (offset in CZ_TIMEZONE applied literally)", "datetime NY", "NCEI"),
    ("end_datetime_ncei", "Latest NCEI NYC record end", "datetime NY", "NCEI"),
    ("start_datetime_obs", "Observed run start (MRMS rain run / ASOS wind run); null if no run", "datetime NY", "MRMS; ASOS"),
    ("end_datetime_obs", "Observed run end (exclusive)", "datetime NY", "MRMS; ASOS"),
    ("window_source", "Which source set start/end: mrms_rain_run, asos_wind_run, ncei_window, tc_track_window, ...", "string", "built"),
    ("obs_method", "How the peak hour and observed window were found", "string", "built"),
    ("start_date", "Local calendar date of start_datetime", "date", "built"),
    ("end_date", "Local calendar date of the last event minute", "date", "built"),
    ("duration_hours", "end_datetime - start_datetime", "hours", "built"),
    ("peak_hour", "Max citywide zone-max MRMS hour (rain events) or max-gust / temp / surge hour (others)", "datetime NY", "MRMS; ASOS; CO-OPS"),
    ("first_watch_issued", "Earliest relevant NWS watch issue time in [start-72h, end]", "datetime NY", "IEM VTEC"),
    ("first_warning_issued", "Earliest relevant NWS warning issue time in [start-72h, end]", "datetime NY", "IEM VTEC"),
    ("nws_products", "Relevant VTEC products PH.SIG, ';'-joined (A watch, W warning, Y advisory)", "string", "IEM VTEC"),
    ("flash_flood_emergency", "Flash Flood Emergency issued (not in the VTEC feed; manual file only, else NA)", "bool", "manual"),
    ("warning_lead_hours", "start_datetime - earliest watch/warning (negative = issued after start)", "hours", "built"),
    ("day_of_week_start", "Day name of start_datetime (local)", "string", "built"),
    ("holiday_overlap", "Event dates include a US federal holiday", "bool", "built"),
    ("in_hvfhv_coverage", "Event window inside downloaded HVFHV months", "bool", "built"),
    ("overlapping_event_ids", "Events whose padded (pre/post) windows overlap, ';'-joined", "string", "built"),
    ("rain_total_mm_knyc", "GHCN-Daily PRCP summed over event dates, Central Park", "mm", "GHCN-Daily"),
    ("rain_total_mm_max_station", "Max over Central Park/LGA/JFK of PRCP summed over event dates", "mm", "GHCN-Daily"),
    ("rain_max_1h_mm_asos", "Max ASOS p01i over event hours, any of NYC/LGA/JFK/EWR", "mm", "IEM ASOS"),
    ("mrms_rain_city_mean_mm", "Event-total MRMS rain, area-weighted mean over the 5-borough taxi zones", "mm", "MRMS"),
    ("mrms_rain_zone_max_mm", "Max over zones of event-total MRMS rain", "mm", "MRMS"),
    ("mrms_rain_max_1h_zone_mm", "Max zone-hour MRMS rain in the event", "mm/h", "MRMS"),
    ("mrms_share_zones_over_50mm", "Share of taxi zones with event-total rain > 50 mm", "share", "MRMS"),
    ("wind_max_sustained_ms", "Max ASOS sustained wind, LGA/JFK", "m/s", "IEM ASOS"),
    ("gust_max_ms", "Max ASOS gust, LGA/JFK", "m/s", "IEM ASOS"),
    ("gust_station", "Station of the max gust", "string", "IEM ASOS"),
    ("temp_max_c", "Central Park TMAX over event dates", "deg C", "GHCN-Daily"),
    ("temp_min_c", "Central Park TMIN over event dates", "deg C", "GHCN-Daily"),
    ("snowfall_mm", "Central Park SNOW summed over event dates", "mm", "GHCN-Daily"),
    ("water_level_max_m_mhhw", "Max Battery hourly water level, event window +-6h", "m above MHHW", "CO-OPS"),
    ("surge_max_m", "Max Battery (observed - predicted) hourly, event window +-6h", "m", "CO-OPS"),
    ("deaths_direct", "NCEI direct deaths (NA after NCEI coverage ends)", "count", "NCEI"),
    ("deaths_indirect", "NCEI indirect deaths", "count", "NCEI"),
    ("injuries_direct", "NCEI direct injuries", "count", "NCEI"),
    ("injuries_indirect", "NCEI indirect injuries", "count", "NCEI"),
    ("deaths_in_vehicle", "Fatalities with location 'Vehicle/Towed Trailer'", "count", "NCEI fatalities"),
    ("deaths_in_home", "Fatalities in 'Permanent Home' or 'Mobile/Trailer Home'", "count", "NCEI fatalities"),
    ("damage_property_usd", "NWS property damage estimate (nominal)", "USD", "NCEI"),
    ("damage_crops_usd", "NWS crop damage estimate (nominal)", "USD", "NCEI"),
    ("damage_property_usd_2024", "Property damage deflated by CPI-U to 2024 dollars", "USD 2024", "NCEI; FRED"),
    ("nfip_claims_n", "NFIP claims, NYC counties, dateOfLoss in event dates", "count", "OpenFEMA NfipClaims v3"),
    ("nfip_paid_usd", "NFIP net building + contents + ICC payments, same claims", "USD", "OpenFEMA NfipClaims v3"),
    ("fema_ihp_usd", "FEMA IHP approved dollars (owners + renters), NYC counties, matched disasters", "USD", "OpenFEMA Housing Assistance v2"),
    ("fema_pa_obligated_usd", "FEMA PA federal share obligated, NYC counties, matched disasters", "USD", "OpenFEMA PA projects v2"),
    ("fema_dollars_shared", "A matched FEMA disaster also matches another event (dollars not split)", "bool", "built"),
    ("n_flood_311", "311 flooding complaints created in [start, end + 24h)", "count", "NYC 311"),
    ("fema_declared", "A FEMA declaration designating a NYC county overlaps the event (+-12h)", "bool", "OpenFEMA"),
    ("fema_disaster_numbers", "FEMA disaster numbers, ';'-joined", "string", "OpenFEMA"),
    ("fema_declaration_types", "DR / EM / FM", "string", "OpenFEMA"),
    ("fema_declaration_date", "Earliest declaration date", "date", "OpenFEMA"),
    ("fema_incident_begin", "Incident period begin", "date", "OpenFEMA"),
    ("fema_incident_end", "Incident period end", "date", "OpenFEMA"),
    ("fema_title", "Declaration title(s)", "string", "OpenFEMA"),
    ("fema_ia_declared", "Individual assistance (IA or IHP) declared for a NYC county", "bool", "OpenFEMA"),
    ("fema_pa_declared", "Public assistance declared for a NYC county", "bool", "OpenFEMA"),
    ("fema_hm_declared", "Hazard mitigation declared for a NYC county", "bool", "OpenFEMA"),
    ("fema_nyc_counties", "Designated NYC counties, ';'-joined", "string", "OpenFEMA"),
    ("nyc_state_of_emergency", "NYC state of emergency declared (tropical events, manual)", "bool", "manual"),
    ("nyc_travel_ban", "NYC travel ban (tropical events, manual)", "bool", "manual"),
    ("manual_source_urls", "URLs backing the manual fields", "string", "manual"),
    ("sources", "Source list", "string", "built"),
    ("ncei_coverage", "Event starts before the end of the Storm Events release (else impacts are NA)", "bool", "built"),
    ("review_status", "'auto' or 'check' (see notes)", "string", "built"),
    ("notes", "Why an event is flagged 'check'", "string", "built"),
]


def write_outputs(ev, ncei, zones) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    names = [c[0] for c in COLUMNS]
    missing = [c for c in names if c not in ev.columns]
    assert not missing, f"columns without data: {missing}"
    out = ev[names].copy()
    for c in out.columns:
        if str(out[c].dtype).startswith("datetime64[ns, "):
            out[c] = out[c].dt.tz_convert(NY)
    assert out["event_id"].is_unique
    assert out["start_datetime"].notna().all() and out["end_datetime"].notna().all()
    assert str(out["start_datetime"].dt.tz) == NY

    # borough table
    key = ev[["event_id", "cluster"]]
    nb = ncei.groupby(["cluster", "borough"]).agg(
        deaths_direct=("DEATHS_DIRECT", "sum"), deaths_indirect=("DEATHS_INDIRECT", "sum"),
        injuries_direct=("INJURIES_DIRECT", "sum"), injuries_indirect=("INJURIES_INDIRECT", "sum"),
        damage_property_usd=("damage_property_usd", "sum"), n_ncei_records=("EVENT_ID", "size")).reset_index()
    grid = key.merge(pd.DataFrame({"borough": BOROUGHS}), how="cross")
    b = grid.merge(nb, on=["cluster", "borough"], how="left")
    for c in ("deaths_direct", "deaths_indirect", "injuries_direct", "injuries_indirect", "n_ncei_records"):
        b[c] = b[c].fillna(0).astype(int)
    b["damage_property_usd"] = b["damage_property_usd"].fillna(0.0)
    b = b.merge(STATE["nfip_borough"], on=["event_id", "borough"], how="left")
    b = b.merge(STATE["n311_borough"], on=["event_id", "borough"], how="left")
    b["nfip_claims_n"] = b["nfip_claims_n"].fillna(0).astype(int)
    b["nfip_paid_usd"] = b["nfip_paid_usd"].fillna(0.0)
    b["n_flood_311"] = b["n_flood_311"].fillna(0).astype(int)
    b["fema_designated"] = [bor in STATE["fema_borough"].get(e, set()) for e, bor in zip(b["event_id"], b["borough"])]
    z = STATE["mrms_zone"]
    zb = z.groupby(["event_id", "borough"]).apply(
        lambda d: pd.Series(dict(mrms_rain_mean_mm=(d["tot_mm"] * d["area_sqmi"]).sum() / d["area_sqmi"].sum(),
                                 mrms_rain_zone_max_mm=d["tot_mm"].max())), include_groups=False).reset_index()
    b = b.merge(zb, on=["event_id", "borough"], how="left").drop(columns="cluster")

    files = {"events": OUT_DIR / "nyc_disaster_events.parquet", "events_csv": OUT_DIR / "nyc_disaster_events.csv",
             "borough": OUT_DIR / "nyc_disaster_event_borough.parquet",
             "ncei": OUT_DIR / "nyc_disaster_ncei_records.parquet", "review": OUT_DIR / "nyc_disaster_review.csv",
             "codebook": OUT_DIR / "nyc_disaster_codebook.md"}
    for k, p in files.items():
        if p.exists():
            print(f"WARNING: {p} already exists - overwriting")
    print(out.dtypes.to_string())
    out.to_parquet(files["events"], index=False, engine="pyarrow")
    out.to_csv(files["events_csv"], index=False)
    b.to_parquet(files["borough"], index=False, engine="pyarrow")
    staging = ncei.drop(columns=["DAMAGE_PROPERTY", "DAMAGE_CROPS"]).copy()
    staging.to_parquet(files["ncei"], index=False, engine="pyarrow")
    out.loc[out["review_status"] == "check", ["event_id", "event_name", "start_datetime", "end_datetime",
                                              "n_ncei_records", "window_source", "notes"]].to_csv(
        files["review"], index=False)
    with open(files["codebook"], "w", encoding="utf-8") as f:
        f.write("# NYC disaster catalog codebook\n\nBuilt by code/build/build_disaster_catalog.py. "
                "All timestamps are America/New_York (tz-aware). One row per event in "
                "`nyc_disaster_events.parquet`; `nyc_disaster_event_borough.parquet` is event x borough; "
                "`nyc_disaster_event_hours.parquet` (build_disaster_event_hours.py) is the hourly merge key.\n\n"
                "| variable | definition | unit / type | source |\n|---|---|---|---|\n")
        for n, d, u, s in COLUMNS:
            f.write(f"| {n} | {d} | {u} | {s} |\n")
    for k in ("events", "borough", "ncei"):
        r = pd.read_parquet(files[k], engine="pyarrow")
        print(f"Written {len(r):,} rows x {r.shape[1]} columns to {files[k]}")
    r = pd.read_parquet(files["events"], engine="pyarrow")
    assert str(r["start_datetime"].dt.tz) == NY, "tz did not survive the parquet round trip"
    print(f"Date range: {r['start_datetime'].min()} to {r['end_datetime'].max()}; "
          f"tropical events: {int(r['is_tropical'].sum())}; review flags: {int((r['review_status'] == 'check').sum())}")


if __name__ == "__main__":
    main()
