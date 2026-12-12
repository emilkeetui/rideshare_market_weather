# ============================================================
# Script: build_disaster_zone_timing.py
# Purpose: MEASURE event timing per taxi zone for every event in the NYC disaster catalog,
#          from physical data already on disk (no downloads), instead of using NCEI report
#          times. Rain-type hazards (tropical cyclone, flash flood, severe thunderstorm,
#          winter storm) are timed per zone from MRMS hourly rain; heat/cold per zone from
#          URMA 2 m temperature; wind citywide from ASOS gusts; coastal flood citywide from
#          the CO-OPS Battery surge. Events whose measurement is not confirmed are flagged
#          `reported_only` (they never fall back to NCEI times silently). Plan:
#          .claude/plans/nyc-disaster-event-catalog.md, "Step 3 (revised 2026-12-03)".
# Inputs:  clean_data/disaster/nyc_disaster_events.parquet      (event list; read-only here)
#          clean_data/disaster/nyc_disaster_ncei_records.parquet (zone UGC -> borough map)
#          clean_data/weather_zone_hour.parquet   (MRMS precip_mm, URMA temp_c; hour-BEGINNING
#                                                  label; tz America/New_York)
#          raw_data/weather/asos/asos_nyc_2019_2026.csv, raw_data/weather/coops/battery_*.csv
#          raw_data/flooding/nyc311/nyc311_flooding_2019_today.csv
#          raw_data/disasters/nws_vtec/vtec_*.json
#          raw_data/taxi_zones/{taxi_zone_lookup.csv,taxi_zones_shp/}
# Outputs: clean_data/disaster/nyc_disaster_event_timing.parquet  (one row per event)
#          clean_data/disaster/nyc_disaster_zone_hours.parquet    (event x zone x hour)
#          clean_data/disaster/nyc_disaster_events.{parquet,csv}  (OVERWRITTEN: start/end/peak := measured;
#                                                  Step 2 values kept as *_catalog; user-approved 2026-12-03)
# Run:     after build_disaster_catalog.py; pass --overwrite when the outputs already exist.
# Timezones: every stored timestamp is America/New_York (tz-aware). Nothing is converted
#          twice: weather_zone_hour.parquet is already local; ASOS / CO-OPS / VTEC are UTC and
#          are used as UTC internally (hour index = hours since the Unix epoch, DST-safe) and
#          converted to NY only when written; 311 `created_date` is a naive NYC wall clock
#          (Socrata floating timestamp) localised to NY once, in load_311().
# Author: EK  Date: 2026-12-03
# ============================================================

import glob
import json
import sys
import time
from pathlib import Path

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

# reuse helpers and constants from the catalog build (see its __main__ guard)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_disaster_catalog as cat  # noqa: E402

PROJECT_ROOT = cat.PROJECT_ROOT
RAW = cat.RAW
OUT_DIR = cat.OUT_DIR
NY = cat.NY
WEATHER = PROJECT_ROOT / "clean_data" / "weather_zone_hour.parquet"
EVENTS = OUT_DIR / "nyc_disaster_events.parquet"
NCEI_STAGING = OUT_DIR / "nyc_disaster_ncei_records.parquet"
OUT_TIMING = OUT_DIR / "nyc_disaster_event_timing.parquet"
OUT_ZONE_HOURS = OUT_DIR / "nyc_disaster_zone_hours.parquet"
EVENTS_CSV = OUT_DIR / "nyc_disaster_events.csv"
CATALOG_TIME_COLS = ("start_datetime", "end_datetime", "peak_hour")

# ---- thresholds and rules (plan Step 3; all measured-timing constants live here) ----
ZONE_RAIN_THRESHOLD_MM = 2.5     # zone-hour exposed if MRMS precip_mm >= this (== catalog RAIN_RUN_THRESHOLD_MM)
RAIN_SENSITIVITY_MM = 7.6        # 0.3 in/h, sensitivity run for tropical events (printed, not written)
RAIN_GAP_HOURS = 1               # a run may bridge <= this many sub-threshold (valid) hours
HEAT_C = 32.0                    # URMA temp_c >= this is exposed (90 F; user-approved 2026-12-03)
COLD_C = -12.0                   # URMA temp_c <= this is exposed (user-approved 2026-12-03)
TEMP_GAP_HOURS = 12              # heat/cold runs bridge the diurnal cycle (night < 32 C is still the same heat wave)
MIN_COVER = 0.5                  # precip_/temp_cover_share below this breaks a run (zone-hour flagged weather_missing)
WIND_RUN_THRESHOLD_MS = cat.WIND_RUN_THRESHOLD_MS   # 12 m/s, ASOS max(gust, sustained)
SURGE_THRESHOLD_M = 0.5          # Battery observed - predicted water level (m); a-priori choice, not tuned
WIND_STATIONS = ["LGA", "JFK", "EWR"]    # KNYC (Central Park) is tree-sheltered
SEARCH_PAD_HOURS = cat.SEARCH_PAD_HOURS  # 12 h pad for zone-source events
CITYWIDE_PAD_HOURS = 3           # pad for ASOS / CO-OPS events (matches the catalog's non-rain pad)
CONFIRM_PAD_HOURS = 2            # a citywide run must overlap the NCEI window +- this, else reported_only
FETCH_PAD_HOURS = 96             # weather is fetched this far beyond the search region so runs can extend
LAG_PAD_HOURS = 12               # 311 lag: first complaint in [onset - pad, zone end + pad)
UNION_PAD_HOURS = 7              # tropical union window = hull(NCEI window, catalog start/end) +- this. User asked to include
                                 # Isaias's 03:00-04:00 rain (7 h before its window) but not Ida's morning showers (last exposed
                                 # hour 09:00, 8 h before its 17:00 window): 7 h is the only value doing both (2026-12-03)
TC_HIT_KM = 150                  # tropical storms timed only if closest approach <= this (Fay, Isaias, Elsa, Henri, Ida);
                                 # remote remnants (Zeta, Fred, Debby) -> reported_only (user decision 2026-12-03)
SENSITIVITY_ONLY_TROPICAL = True

NS_PER_H = 3_600_000_000_000
BOROUGH_ORDER = ["Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island"]
COUNTY_UGC_BOROUGH = {"NYC005": "Bronx", "NYC047": "Brooklyn", "NYC061": "Manhattan",
                      "NYC081": "Queens", "NYC085": "Staten Island"}

ZONE_RAIN_TYPES = {"tropical_cyclone", "flash_flood", "severe_thunderstorm", "winter_storm"}
LAG_311_TYPES = {"tropical_cyclone", "flash_flood", "severe_thunderstorm"}   # rain events only (not winter)
SOURCE_BY_TYPE = {**{t: "mrms_zone" for t in ZONE_RAIN_TYPES},
                  "heat": "urma_zone", "cold": "urma_zone", "wind": "asos_station",
                  "coastal_flood": "coops_station", "other": "reported_only"}

# The 8 events with event_type_primary == "other" are all NCEI "Rip Current" records (surf/drowning
# events). Nothing on disk measures surf or rip-current risk (no wave/swell product; MRMS, URMA,
# ASOS wind and the CO-OPS surge are not defining variables), so no hazard rule applies.
OTHER_RULES = {"Rip Current": ("reported_only",
                               "surf/rip-current hazard; no wave or rip product on disk; "
                               "MRMS/ASOS/CO-OPS thresholds do not define it")}


# ---------------- small helpers ----------------

def ts_to_h(ts: pd.Timestamp) -> int:
    """tz-aware timestamp -> hours since the Unix epoch (UTC), floored."""
    return int(ts.tz_convert("UTC").value // NS_PER_H)


def ts_to_h_ceil(ts: pd.Timestamp) -> int:
    return int(-((-ts.tz_convert("UTC").value) // NS_PER_H))


def h_to_ts(h) -> pd.Timestamp:
    return pd.Timestamp(int(h) * NS_PER_H, tz="UTC").tz_convert(NY)


def hours_to_ny(h: np.ndarray) -> pd.Series:
    """int64 epoch-hours (negative = missing) -> tz-aware America/New_York Series (NaT where missing)."""
    ns = np.asarray(h, dtype="int64") * NS_PER_H
    arr = ns.view("datetime64[ns]").copy()
    arr[np.asarray(h) < 0] = np.datetime64("NaT")
    return pd.Series(arr).dt.tz_localize("UTC").dt.tz_convert(NY)


def nat_or(ts):
    return ts if pd.notna(ts) else pd.NaT


# ---------------- loaders ----------------

def load_zone_borough() -> tuple[np.ndarray, np.ndarray]:
    """Sorted weather zone ids (263) and the borough index of each (-1 = not a five-borough zone)."""
    lk = pd.read_csv(RAW / "taxi_zones" / "taxi_zone_lookup.csv").rename(
        columns={"LocationID": "pu_zone_id", "Borough": "borough"})
    zone_ids = duckdb.sql("select distinct pu_zone_id from read_parquet('%s') order by 1" % WEATHER.as_posix()
                          ).df()["pu_zone_id"].to_numpy().astype("int32")
    b = lk.set_index("pu_zone_id")["borough"].reindex(zone_ids)
    bidx = b.map({n: i for i, n in enumerate(BOROUGH_ORDER)}).fillna(-1).astype(int).to_numpy()
    print(f"weather zones: {len(zone_ids)}; zones in five boroughs: {(bidx >= 0).sum()}")
    return zone_ids, bidx


def fetch_weather(windows: pd.DataFrame) -> dict:
    """One duckdb range join: weather rows inside each event's fetch window (filters pushed into the scan).
    windows: columns k, lo_h, hi_h (epoch hours, UTC). Returns dict of numpy arrays ordered by k."""
    con = duckdb.connect()
    con.register("evw", windows)
    q = """with w as (select pu_zone_id, cast(epoch(datetime_hour) / 3600 as bigint) as hr, precip_mm,
                              precip_cover_share, temp_c, temp_cover_share
                       from read_parquet('%s'))
           select e.k, w.hr, w.pu_zone_id, w.precip_mm, w.precip_cover_share, w.temp_c, w.temp_cover_share
           from w join evw e on w.hr >= e.lo_h and w.hr < e.hi_h order by e.k""" % WEATHER.as_posix()
    d = con.sql(q).fetchnumpy()
    print(f"weather rows fetched for all event windows: {len(d['k']):,}")
    return d


def event_grids(d: dict, a: int, b: int, zmap: np.ndarray, n_zones: int, lo_h: int, hi_h: int) -> dict:
    """Dense (zone, hour) float32 grids for one event from rows d[a:b]; hours outside the data stay NaN."""
    H = hi_h - lo_h
    zi = zmap[d["pu_zone_id"][a:b]]
    hi = d["hr"][a:b] - lo_h
    out = {}
    for c in ("precip_mm", "precip_cover_share", "temp_c", "temp_cover_share"):
        g = np.full((n_zones, H), np.nan, dtype="float32")
        g[zi, hi] = np.ma.filled(d[c][a:b].astype("float32"), np.nan)     # duckdb returns NULL as masked
        out[c] = g
    return out


def load_asos_wind() -> pd.Series:
    """Hourly (UTC) max over WIND_STATIONS of max(gust, sustained) in m/s. ASOS routine :51 METAR is
    stamped by its clock hour (hour_utc = floor), the same convention as the catalog."""
    a = cat.load_asos()
    a = a[a["station"].isin(WIND_STATIONS)]
    return a.groupby("hour_utc")["wind_ms"].max().dropna().sort_index()


def load_311(zone_ids: np.ndarray) -> pd.DataFrame:
    """311 flood complaints -> taxi zone (point-in-polygon) and UTC hour index."""
    d = pd.read_csv(RAW / "flooding" / "nyc311" / "nyc311_flooding_2019_today.csv",
                    usecols=["unique_key", "created_date", "latitude", "longitude"])
    n0 = len(d)
    d["latitude"] = pd.to_numeric(d["latitude"], errors="coerce")
    d["longitude"] = pd.to_numeric(d["longitude"], errors="coerce")
    nocoord = d["latitude"].isna() | d["longitude"].isna() | (d["latitude"] == 0)
    print(f"311 records {n0:,}; dropped for missing coordinates: {int(nocoord.sum()):,}")
    d = d[~nocoord].drop_duplicates("unique_key").copy()
    shp = glob.glob(str(RAW / "taxi_zones" / "taxi_zones_shp" / "**" / "*.shp"), recursive=True)
    zones = gpd.read_file(shp[0])[["LocationID", "geometry"]].to_crs(2263)
    pts = gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d["longitude"], d["latitude"], crs=4326)).to_crs(2263)
    print(f"311 points CRS: {pts.crs}; zones CRS: {zones.crs}")
    assert pts.crs == zones.crs, "CRS mismatch before 311 spatial join"
    j = gpd.sjoin(pts, zones, how="left", predicate="within")
    j = j.drop_duplicates("unique_key")
    outside = j["LocationID"].isna()
    print(f"311 points in no taxi zone (dropped): {int(outside.sum()):,}")
    j = j[~outside].copy()
    j["pu_zone_id"] = j["LocationID"].astype("int32")
    j = j[j["pu_zone_id"].isin(zone_ids)]
    # created_date: naive NYC wall clock -> NY once; ambiguous fall-back hour dropped (counted)
    ts = pd.to_datetime(j["created_date"]).dt.tz_localize(NY, ambiguous="NaT", nonexistent="shift_forward")
    print(f"311 timestamps dropped (ambiguous DST hour): {int(ts.isna().sum())}; "
          f"range {ts.min()} -> {ts.max()}")
    j = j[ts.notna()].copy()
    j["hr"] = (ts[ts.notna()].dt.tz_convert("UTC").dt.floor("h").astype("int64") // NS_PER_H).astype("int64")
    print(f"311 complaints assigned to zone-hours: {len(j):,}")
    return j[["pu_zone_id", "hr"]].sort_values(["pu_zone_id", "hr"]).reset_index(drop=True)


def load_vtec() -> pd.DataFrame:
    """All VTEC products for NYC county UGCs and forecast-zone UGCs, with the borough of each UGC.
    Zone UGC -> borough comes from the Storm Events staging table (CZ_TYPE=Z: UGC = NYZ + 3-digit CZ_FIPS)."""
    st = pd.read_parquet(NCEI_STAGING, engine="pyarrow", columns=["CZ_TYPE", "CZ_FIPS", "borough"])
    z = st[st["CZ_TYPE"] == "Z"].drop_duplicates(["CZ_FIPS", "borough"])
    ugc_borough = dict(COUNTY_UGC_BOROUGH)
    ugc_borough.update({"NYZ" + str(int(r.CZ_FIPS)).zfill(3): r.borough for r in z.itertuples()})
    rows = []
    for f in sorted(glob.glob(str(RAW / "disasters" / "nws_vtec" / "vtec_*.json"))):
        rows += json.load(open(f, encoding="utf-8")).get("events", [])
    v = pd.DataFrame(rows)
    v["issue_h"] = (pd.to_datetime(v["issue"], utc=True).astype("int64") / NS_PER_H)
    v["expire_h"] = (pd.to_datetime(v["expire"], utc=True).astype("int64") / NS_PER_H)
    v["borough"] = v["ugc"].map(ugc_borough)
    n0 = len(v)
    v = v[v["borough"].notna() & (v["significance"] == "W")].copy()
    print(f"VTEC products {n0:,}; warnings (sig W) with a borough: {len(v):,}; UGC map: {ugc_borough}")
    return v[["ugc", "borough", "phenomena", "issue_h", "expire_h"]].reset_index(drop=True)


# ---------------- measurement ----------------

def extend_run(exp: np.ndarray, valid: np.ndarray, i: int, step: int, gap: int) -> int:
    """Walk from exposed hour i in direction `step`; bridge <= gap consecutive valid sub-threshold hours;
    a missing/low-cover hour (not valid) breaks the run. Returns the last exposed index of the run."""
    j, miss, k, n = i, 0, i + step, len(exp)
    while 0 <= k < n:
        if exp[k]:
            j, miss = k, 0
        elif valid[k] and miss < gap:
            miss += 1
        else:
            break
        k += step
    return j


def measure_zone_source(G: dict, var: str, cov: str, thr: float, sign: int, gap: int,
                        r0: int, r1: int, union: tuple | None = None) -> dict:
    """Per-zone run. sign=+1: exposed if value >= thr (rain, heat); sign=-1: value <= thr (cold).
    Region [r0, r1) (indices into the event grid) is where each zone's peak is searched; the run around
    that peak may extend beyond the region. Returns onset/end(exclusive)/peak as grid indices (-1 = none).
    union=(u0, u1) (tropical events, user decision 2026-12-03: union restricted to the storm window): the run
    spans the zone's FIRST to LAST exposed hour inside [u0, u1) (grid indices = catalog/NCEI storm window +-
    UNION_PAD_HOURS), each extended outward, so multi-band storms (Elsa, Henri) give every zone one window
    covering all bands. Rain outside [u0, u1) (e.g. Ida's morning showers) is not merged: a gap cap cannot
    separate it (Ida gaps 7-8 h vs Elsa 6-11 h). A zone with no exposed hour in [u0, u1) falls back to the
    single-peak rule. The peak is the wettest hour inside the final run. exp_grid keeps the gaps."""
    x = sign * G[var]
    valid = ~np.isnan(x) & (G[cov] >= MIN_COVER)
    t = sign * thr
    exp = valid & (x >= t)
    nz = x.shape[0]
    onset = np.full(nz, -1, dtype="int64")
    end = np.full(nz, -1, dtype="int64")
    peak = np.full(nz, -1, dtype="int64")
    pkval = np.full(nz, -np.inf)
    for z in range(nz):
        if not exp[z, r0:r1].any():
            continue
        xs = np.where(valid[z, r0:r1], x[z, r0:r1], -np.inf)
        pk = r0 + int(np.argmax(xs))
        hit = np.flatnonzero(exp[z, max(r0, union[0]):min(r1, union[1])]) + max(r0, union[0]) if union else []
        if len(hit):
            lo = extend_run(exp[z], valid[z], int(hit[0]), -1, gap)
            hi = extend_run(exp[z], valid[z], int(hit[-1]), +1, gap)
            pk = lo + int(np.argmax(np.where(valid[z, lo:hi + 1], x[z, lo:hi + 1], -np.inf)))
        else:
            lo = extend_run(exp[z], valid[z], pk, -1, gap)
            hi = extend_run(exp[z], valid[z], pk, +1, gap)
        onset[z], end[z], peak[z], pkval[z] = lo, hi + 1, pk, x[z, pk]
    ex = onset >= 0
    n_edge = int(((onset[ex] == 0) | (end[ex] == x.shape[1])).sum())
    if n_edge:
        print(f"  WARNING: {n_edge} zone runs reach the edge of the fetched window (FETCH_PAD_HOURS) and may be truncated")
    out = dict(onset=onset, end=end, peak=peak, exposed=ex, exp_grid=exp, valid=valid, n_zones=int(ex.sum()))
    if ex.any():
        out["start"] = int(onset[ex].min())
        out["end_city"] = int(end[ex].max())
        out["peak_city"] = int(peak[int(np.argmax(pkval))])
    return out


def measure_citywide(series: pd.Series, thr: float, lo_h: int, hi_h: int, ncei_lo_h, ncei_hi_h,
                     sign: int = 1) -> dict:
    """Citywide hourly series (index = UTC hourly). The run is the contiguous exposed hours around the
    in-region peak; it must overlap the NCEI window +- CONFIRM_PAD_HOURS or the event is reported_only."""
    idx_h = (series.index.astype("int64") // NS_PER_H)
    sub = series[(idx_h >= lo_h) & (idx_h < hi_h)]
    if sub.empty or (sub.max() < thr):
        return dict(reason="no_hour_over_threshold_in_search_region")
    pk = sub.idxmax()
    a, b = cat.contiguous_run(series, thr, pk)
    a_h, b_h = int(a.value // NS_PER_H), int(b.value // NS_PER_H)
    pk_h = int(pk.value // NS_PER_H)
    pad = CONFIRM_PAD_HOURS
    if not (a_h < ncei_hi_h + pad and b_h > ncei_lo_h - pad):
        return dict(reason="run_does_not_overlap_ncei_window")
    return dict(start=a_h, end_city=b_h, peak_city=pk_h, onset_h=a_h, end_h=b_h)


# ---------------- per-event driver ----------------

def has_val(x) -> bool:
    return pd.notna(x)


def main() -> None:
    t_start = time.time()
    overwrite = "--overwrite" in sys.argv     # pass only after the user has approved replacing the outputs
    for p in (OUT_TIMING, OUT_ZONE_HOURS):
        if p.exists():
            if not overwrite:
                sys.exit(f"STOP: {p} already exists - refusing to overwrite (rerun with --overwrite once approved)")
            print(f"WARNING: {p} already exists - overwriting (--overwrite)")
    tmp_zone_hours = OUT_ZONE_HOURS.with_suffix(".parquet.tmp")
    ev = pd.read_parquet(EVENTS, engine="pyarrow")
    # update_catalog() overwrites the catalog's start/end/peak with measured values and keeps the Step 2 values as
    # *_catalog. Measurement always starts from the Step 2 values, so reruns do not feed on their own output.
    for c in CATALOG_TIME_COLS:
        if f"{c}_catalog" in ev.columns:
            ev[c] = ev[f"{c}_catalog"]
    ev = ev.sort_values("start_datetime").reset_index(drop=True)
    print(f"events: {len(ev)}; types: {ev['event_type_primary'].value_counts().to_dict()}")
    assert str(ev["start_datetime"].dt.tz) == NY
    assert set(ev["event_type_primary"]) <= set(SOURCE_BY_TYPE), "unmapped event_type_primary"

    # 'other' events: every NCEI type must have an explicit rule
    for _, r in ev[ev["event_type_primary"] == "other"].iterrows():
        assert all(t in OTHER_RULES for t in str(r["ncei_event_types"]).split(";")), r["event_id"]

    zone_ids, zone_bor = load_zone_borough()
    nz = len(zone_ids)
    zmap = np.full(int(zone_ids.max()) + 1, -1, dtype="int64")
    zmap[zone_ids] = np.arange(nz)

    # ---- event search regions and fetch windows ----
    reg = []
    for _, r in ev.iterrows():
        src = SOURCE_BY_TYPE[r["event_type_primary"]]
        ncei_s, ncei_e = r["start_datetime_ncei"], r["end_datetime_ncei"]
        if src in ("mrms_zone", "urma_zone"):
            cand_s, cand_e = [ncei_s], [ncei_e]
            if r["is_tropical"]:        # NCEI window U track/observed window (catalog start/end hull the track-window rain)
                cand_s.append(r["start_datetime"])
                cand_e.append(r["end_datetime"])
            s0, e0 = pd.Series(cand_s).min(), pd.Series(cand_e).max()
            pad = SEARCH_PAD_HOURS
        else:
            s0, e0, pad = (ncei_s if has_val(ncei_s) else r["start_datetime"]), \
                          (ncei_e if has_val(ncei_e) else r["end_datetime"]), CITYWIDE_PAD_HOURS
        r_lo = ts_to_h(s0) - pad
        r_hi = ts_to_h_ceil(e0) + pad
        reg.append(dict(region_lo_h=r_lo, region_hi_h=r_hi, fetch_lo_h=r_lo - FETCH_PAD_HOURS,
                        fetch_hi_h=r_hi + FETCH_PAD_HOURS))
    reg = pd.DataFrame(reg)
    ev = pd.concat([ev, reg], axis=1)
    windows = pd.DataFrame({"k": np.arange(len(ev)), "lo_h": ev["fetch_lo_h"], "hi_h": ev["fetch_hi_h"]})
    W = fetch_weather(windows)
    bounds = np.searchsorted(W["k"], np.arange(len(ev) + 1))

    asos_wind = load_asos_wind()
    coops = cat.load_coops()["surge_m"].dropna().sort_index()
    f311 = load_311(zone_ids)
    f311_by_zone = {z: g["hr"].to_numpy() for z, g in f311.groupby("pu_zone_id")}
    vtec = load_vtec()
    print(f"311 coverage: {h_to_ts(f311['hr'].min())} -> {h_to_ts(f311['hr'].max())}")

    writer = None
    schema = None
    trows, vtec_rows, sens_rows, store = [], [], [], {}
    n_rows = 0

    for k, r in ev.iterrows():
        eid, etype = r["event_id"], r["event_type_primary"]
        src_rule = SOURCE_BY_TYPE[etype]
        ncei_s, ncei_e = r["start_datetime_ncei"], r["end_datetime_ncei"]
        lo_h, hi_h = int(r["fetch_lo_h"]), int(r["fetch_hi_h"])
        r0, r1 = int(r["region_lo_h"]) - lo_h, int(r["region_hi_h"]) - lo_h
        G = event_grids(W, bounds[k], bounds[k + 1], zmap, nz, lo_h, hi_h)
        union_win = None
        if r["is_tropical"]:      # storm window = hull(NCEI, catalog start/end), grid indices relative to lo_h
            u_s = pd.Series([r["start_datetime"], ncei_s]).min()
            u_e = pd.Series([r["end_datetime"], ncei_e]).max()
            union_win = (ts_to_h(u_s) - UNION_PAD_HOURS - lo_h, ts_to_h_ceil(u_e) + UNION_PAD_HOURS - lo_h)
        tc_hit = bool(r["is_tropical"]) and has_val(r["tc_closest_km"]) and r["tc_closest_km"] <= TC_HIT_KM
        remote_tc = bool(r["is_tropical"]) and not tc_hit

        source, resolution, reason, thr_used, thr_unit = "reported_only", "citywide", None, np.nan, ""
        m = None
        if etype == "other":
            reason = "; ".join(OTHER_RULES[t][1] for t in str(r["ncei_event_types"]).split(";"))[:200]
        elif remote_tc:
            reason = f"remote_tc: closest approach {r['tc_closest_km']:.0f} km > TC_HIT_KM={TC_HIT_KM}; city rain not attributable"
        elif src_rule == "mrms_zone":
            thr_used, thr_unit = ZONE_RAIN_THRESHOLD_MM, "mm/h"
            m = measure_zone_source(G, "precip_mm", "precip_cover_share", thr_used, +1, RAIN_GAP_HOURS, r0, r1,
                                    union=union_win)
            source, resolution = ("mrms_zone", "zone") if m["n_zones"] > 0 else ("reported_only", "citywide")
            if m["n_zones"] == 0:
                reason = "no_zone_over_threshold_in_search_region"
        elif src_rule == "urma_zone":
            hot = etype == "heat"
            thr_used, thr_unit = (HEAT_C if hot else COLD_C), "degC"
            m = measure_zone_source(G, "temp_c", "temp_cover_share", thr_used, +1 if hot else -1,
                                    TEMP_GAP_HOURS, r0, r1)
            source, resolution = ("urma_zone", "zone") if m["n_zones"] > 0 else ("reported_only", "citywide")
            if m["n_zones"] == 0:
                reason = "no_zone_over_threshold_in_search_region"
        else:   # citywide station series
            n_lo = ts_to_h(ncei_s) if has_val(ncei_s) else int(r["region_lo_h"])
            n_hi = ts_to_h_ceil(ncei_e) if has_val(ncei_e) else int(r["region_hi_h"])
            if src_rule == "asos_station":
                thr_used, thr_unit = WIND_RUN_THRESHOLD_MS, "m/s"
                c = measure_citywide(asos_wind, thr_used, int(r["region_lo_h"]), int(r["region_hi_h"]), n_lo, n_hi)
            else:
                thr_used, thr_unit = SURGE_THRESHOLD_M, "m"
                c = measure_citywide(coops, thr_used, int(r["region_lo_h"]), int(r["region_hi_h"]), n_lo, n_hi)
            if "reason" in c:
                reason = c["reason"]
            else:
                source, resolution, m = src_rule, "citywide", c
                m["n_zones"] = nz
                m["onset"] = np.full(nz, c["onset_h"] - lo_h, dtype="int64")      # grid-relative like zone runs
                m["end"] = np.full(nz, c["end_h"] - lo_h, dtype="int64")
                m["peak"] = np.full(nz, c["peak_city"] - lo_h, dtype="int64")
                m["exposed"] = np.ones(nz, dtype=bool)
                m["start"], m["end_city"], m["peak_city"] = c["start"] - lo_h, c["end_city"] - lo_h, c["peak_city"] - lo_h
        measured = source != "reported_only"

        # ---- surge timing (Battery, citywide): coastal floods reuse the main run; hit-city tropical storms get it
        # as a second hazard channel inside the storm window (their main timing is zone rain) ----
        surge = None
        if source == "coops_station":
            surge = dict(start=m["start"] + lo_h, end_city=m["end_city"] + lo_h, peak_city=m["peak_city"] + lo_h)
        elif tc_hit:
            s_lo, s_hi = union_win[0] + lo_h, union_win[1] + lo_h
            c_s = measure_citywide(coops, SURGE_THRESHOLD_M, s_lo, s_hi, s_lo, s_hi)
            surge = None if "reason" in c_s else c_s

        # ---- reported_only: keep NCEI times (or the catalog window for TC-only rows), flag ----
        if not measured:
            rs = ncei_s if has_val(ncei_s) else r["start_datetime"]
            re_ = ncei_e if has_val(ncei_e) else r["end_datetime"]
            win_lo = ts_to_h(rs)
            win_hi = max(ts_to_h_ceil(re_), win_lo + 1)     # zero-duration reports get a 1 h window
            start_abs = end_abs = peak_abs = np.nan
            onset_abs = np.full(nz, -1, dtype="int64")
            end_abs_z = np.full(nz, -1, dtype="int64")
            peak_abs_z = np.full(nz, -1, dtype="int64")
            exposed_z = np.zeros(nz, dtype=bool)
            phase_lo, phase_hi = win_lo, win_hi
            n_exp = 0
            bounds_start, bounds_end = h_to_ts(win_lo), h_to_ts(win_hi)
        else:
            onset_abs = np.where(m["onset"] >= 0, m["onset"] + lo_h, -1)
            end_abs_z = np.where(m["onset"] >= 0, m["end"] + lo_h, -1)
            peak_abs_z = np.where(m["onset"] >= 0, m["peak"] + lo_h, -1)
            exposed_z = m["exposed"]
            start_abs, end_abs, peak_abs = m["start"] + lo_h, m["end_city"] + lo_h, m["peak_city"] + lo_h
            phase_lo, phase_hi = start_abs, end_abs
            n_exp = m["n_zones"]
            bounds_start, bounds_end = h_to_ts(start_abs), h_to_ts(end_abs)
        store[eid] = dict(onset=onset_abs, end=end_abs_z, peak=peak_abs_z, source=source)

        # ---- sensitivity (tropical events, 7.6 mm/h) ----
        if etype == "tropical_cyclone" and SENSITIVITY_ONLY_TROPICAL:
            ms = measure_zone_source(G, "precip_mm", "precip_cover_share", RAIN_SENSITIVITY_MM, +1,
                                     RAIN_GAP_HOURS, r0, r1, union=union_win)
            sens_rows.append(dict(event_id=eid, event_name=r["event_name"], n_base=n_exp if measured else 0,
                                  n_sens=ms["n_zones"],
                                  start_base=h_to_ts(start_abs) if measured else pd.NaT,
                                  start_sens=h_to_ts(ms["start"] + lo_h) if ms["n_zones"] else pd.NaT,
                                  end_base=h_to_ts(end_abs) if measured else pd.NaT,
                                  end_sens=h_to_ts(ms["end_city"] + lo_h) if ms["n_zones"] else pd.NaT,
                                  peak_base=h_to_ts(peak_abs) if measured else pd.NaT,
                                  peak_sens=h_to_ts(ms["peak_city"] + lo_h) if ms["n_zones"] else pd.NaT))

        # ---- zone-hours table range ----
        first_wow = pd.Series([r["first_watch_issued"], r["first_warning_issued"]]).min()
        pb_lo, pb_hi = cat.phase_bounds(bounds_start, bounds_end, first_wow)
        t0, t1 = ts_to_h(pb_lo), ts_to_h(pb_hi)
        hrs = np.arange(t0, t1, dtype="int64")
        T = len(hrs)
        rel = hrs - lo_h
        inside = (rel >= 0) & (rel < hi_h - lo_h)

        def take(grid):
            o = np.full((nz, T), np.nan, dtype="float32")
            o[:, inside] = grid[:, rel[inside]]
            return o

        precip, pcov, temp = take(G["precip_mm"]), take(G["precip_cover_share"]), take(G["temp_c"])
        tcov = take(G["temp_cover_share"])
        if source == "urma_zone":
            wmiss = np.isnan(temp) | ~(tcov >= MIN_COVER)
        else:
            wmiss = np.isnan(precip) | ~(pcov >= MIN_COVER)
        if source in ("mrms_zone", "urma_zone"):
            exp_hr = np.zeros((nz, T), dtype=bool)
            exp_hr[:, inside] = m["exp_grid"][:, rel[inside]]
        elif measured:
            exp_hr = np.broadcast_to((hrs >= phase_lo) & (hrs < phase_hi), (nz, T)).copy()
        else:
            exp_hr = np.zeros((nz, T), dtype=bool)

        a = np.where(exposed_z, onset_abs, phase_lo)[:, None]
        b = np.where(exposed_z, end_abs_z, phase_hi)[:, None]
        phase = np.where(hrs[None, :] < a, "pre", np.where(hrs[None, :] >= b, "post", "during"))
        h_onset = np.where(exposed_z[:, None], (hrs[None, :] - onset_abs[:, None]).astype("float32"), np.nan)
        ev_hour = (np.full((nz, T), np.nan, dtype="float32") if not measured
                   else np.broadcast_to((hrs - peak_abs).astype("float32"), (nz, T)))

        # warning_active: sig-W product of a relevant phenomenon active in the zone's borough during the hour
        ph = set()
        for hz, flag in (("rain", r["hazard_rain"]), ("wind", r["hazard_wind"]), ("surge", r["hazard_surge"]),
                         ("tornado", r["hazard_tornado"]), ("snow", r["hazard_snow"]), ("heat", r["hazard_heat"]),
                         ("cold", r["hazard_cold"]), ("tropical", r["is_tropical"])):
            if flag:
                ph |= cat.HAZARD_PHEN[hz]
        vw = vtec[vtec["phenomena"].isin(ph) & (vtec["issue_h"] < t1) & (vtec["expire_h"] > t0)]
        bor_active = np.zeros((len(BOROUGH_ORDER) + 1, T), dtype=bool)
        for row in vw.itertuples():
            bi = BOROUGH_ORDER.index(row.borough)
            bor_active[bi] |= (row.issue_h < hrs + 1) & (row.expire_h > hrs)
        warn = bor_active[np.where(zone_bor >= 0, zone_bor, len(BOROUGH_ORDER))]

        # 311 complaints per zone-hour
        n311 = np.zeros((nz, T), dtype="int16")
        sub = f311[(f311["hr"] >= t0) & (f311["hr"] < t1)]
        if len(sub):
            np.add.at(n311, (zmap[sub["pu_zone_id"].to_numpy()], sub["hr"].to_numpy() - t0), 1)

        df = pd.DataFrame({"event_id": eid, "pu_zone_id": np.repeat(zone_ids, T).astype("int32")})
        df["datetime_hour"] = hours_to_ny(np.tile(hrs, nz))      # tz America/New_York; rows zone-major, hour-minor
        df["precip_mm"] = precip.ravel()
        df["precip_cover_share"] = pcov.ravel()
        df["temp_c"] = temp.ravel()
        df["weather_missing"] = wmiss.ravel()
        df["exposed_hour"] = exp_hr.ravel()
        df["zone_exposed"] = np.repeat(exposed_z, T)
        df["zone_onset"] = hours_to_ny(np.repeat(onset_abs, T))
        df["zone_end"] = hours_to_ny(np.repeat(end_abs_z, T))
        df["zone_peak_hour"] = hours_to_ny(np.repeat(peak_abs_z, T))
        df["phase"] = phase.ravel()
        df["hours_from_zone_onset"] = h_onset.ravel().astype("float32")
        df["event_hour"] = np.asarray(ev_hour).ravel().astype("float32")
        df["warning_active"] = warn.ravel()
        df["n_flood_311"] = n311.ravel()
        df["surge_active"] = np.broadcast_to((hrs >= surge["start"]) & (hrs < surge["end_city"]), (nz, T)).ravel()             if surge else False     # Battery surge >= SURGE_THRESHOLD_M in this hour (citywide; one gauge)
        df["timing_source"] = source
        tab = pa.Table.from_pandas(df, preserve_index=False) if schema is None else \
            pa.Table.from_pandas(df, schema=schema, preserve_index=False)
        if writer is None:
            assert str(df["datetime_hour"].dt.tz) == NY, "datetime_hour tz is wrong"
            print(df.dtypes)
            schema = tab.schema
            writer = pq.ParquetWriter(tmp_zone_hours, schema)
        writer.write_table(tab)
        n_rows += len(df)

        # ---- timing row ----
        flood_lag = np.nan
        if measured and etype in LAG_311_TYPES:
            lags = []
            for z in np.where(exposed_z)[0]:
                arr = f311_by_zone.get(int(zone_ids[z]))
                if arr is None:
                    continue
                i = np.searchsorted(arr, onset_abs[z] - LAG_PAD_HOURS)
                if i < len(arr) and arr[i] < end_abs_z[z] + LAG_PAD_HOURS:
                    lags.append(arr[i] - onset_abs[z])
            if lags:
                flood_lag = float(np.median(lags))
                vtec_rows += [dict(kind="lag311", event_id=eid, lag=float(x)) for x in lags]
        ncei_overlap = pd.NA
        if measured and has_val(ncei_s):
            if resolution == "zone":
                ncei_overlap = bool(((onset_abs[exposed_z] < ts_to_h_ceil(ncei_e) + CONFIRM_PAD_HOURS) &
                                     (end_abs_z[exposed_z] > ts_to_h(ncei_s) - CONFIRM_PAD_HOURS)).any())
            else:
                ncei_overlap = True       # citywide runs are confirmed against the NCEI window by construction
        # ASOS citywide wind confirmation column (zone-source events)
        aw = asos_wind[(asos_wind.index.astype("int64") // NS_PER_H >= r["region_lo_h"]) &
                       (asos_wind.index.astype("int64") // NS_PER_H < r["region_hi_h"])]
        aw_h = aw.idxmax().tz_convert(NY) if len(aw) else pd.NaT
        aw_v = float(aw.max()) if len(aw) else np.nan
        fwi = r["first_warning_issued"]
        pk_ts = h_to_ts(peak_abs) if measured else pd.NaT
        st_ts = h_to_ts(start_abs) if measured else pd.NaT
        trows.append(dict(
            event_id=eid, event_name=r["event_name"], event_type_primary=etype, is_tropical=bool(r["is_tropical"]),
            timing_source=source, timing_resolution=resolution,
            start_measured=st_ts, end_measured=h_to_ts(end_abs) if measured else pd.NaT, peak_measured=pk_ts,
            n_zones_exposed=int(n_exp), start_ncei=ncei_s, end_ncei=ncei_e,
            ncei_gap_hours=(pk_ts - ncei_s).total_seconds() / 3600 if (measured and has_val(ncei_s)) else np.nan,
            first_warning_issued=fwi,
            warning_to_onset_hours=(st_ts - fwi).total_seconds() / 3600 if (measured and has_val(fwi)) else np.nan,
            flood311_lag_hours_median=flood_lag,
            rain_threshold_mm=ZONE_RAIN_THRESHOLD_MM if src_rule == "mrms_zone" else np.nan,
            threshold_value=thr_used, threshold_unit=thr_unit,
            winter_qpe=bool(etype == "winter_storm"), ncei_overlap=ncei_overlap,
            asos_peak_wind_hour=aw_h, asos_peak_wind_ms=aw_v, reported_only_reason=reason,
            tc_hit_city=tc_hit,
            surge_start_measured=h_to_ts(surge["start"]) if surge else pd.NaT,
            surge_end_measured=h_to_ts(surge["end_city"]) if surge else pd.NaT,
            surge_peak_measured=h_to_ts(surge["peak_city"]) if surge else pd.NaT,
            surge_peak_m=float(coops.get(pd.Timestamp(surge["peak_city"] * NS_PER_H, tz="UTC"), np.nan)) if surge else np.nan,
        ))

        # VTEC warning -> borough onset (zone-source rain events): first FF/SV/TR warning per borough
        if measured and resolution == "zone" and src_rule == "mrms_zone":
            for bi, bname in enumerate(BOROUGH_ORDER):
                zb = exposed_z & (zone_bor == bi)
                if not zb.any():
                    continue
                on_b = int(onset_abs[zb].min())
                for phen in ("FF", "SV", "TR"):
                    w = vtec[(vtec["phenomena"] == phen) & (vtec["borough"] == bname) &
                             (vtec["issue_h"] >= r["region_lo_h"]) & (vtec["issue_h"] < r["region_hi_h"])]
                    if len(w):
                        vtec_rows.append(dict(kind="vtec", event_id=eid, borough=bname, phen=phen,
                                              event_type=etype, lag=float(on_b - w["issue_h"].min())))
        if (k + 1) % 20 == 0:
            print(f"  processed {k + 1}/{len(ev)} events; rows so far {n_rows:,}; {time.time() - t_start:.0f}s")

    writer.close()
    tmp_zone_hours.replace(OUT_ZONE_HOURS)     # written to a temp file so a crash never leaves a partial output
    timing = pd.DataFrame(trows)
    for c in ("start_measured", "end_measured", "peak_measured", "start_ncei", "end_ncei", "first_warning_issued",
              "asos_peak_wind_hour", "surge_start_measured", "surge_end_measured", "surge_peak_measured"):
        timing[c] = pd.to_datetime(timing[c], utc=True).dt.tz_convert(NY)
    timing["ncei_overlap"] = timing["ncei_overlap"].astype("boolean")
    timing["n_zones_exposed"] = timing["n_zones_exposed"].astype("int32")
    timing["is_tropical"] = timing["is_tropical"].astype(bool)
    timing["main_sample"] = timing["timing_source"] != "reported_only"   # user decision 2026-12-03: exclude reported_only
    print(timing.dtypes)
    timing.to_parquet(OUT_TIMING, index=False, engine="pyarrow")
    print(f"Written {n_rows:,} zone-hour rows to {OUT_ZONE_HOURS} ({OUT_ZONE_HOURS.stat().st_size / 1e6:.1f} MB)")
    print(f"Written {len(timing)} timing rows to {OUT_TIMING}")
    report(timing, ev, store, vtec_rows, sens_rows, zone_ids, zone_bor)
    update_catalog(timing)
    print(f"total run time {time.time() - t_start:.0f}s")


# ---------------- catalog update (user decision 2026-12-03) ----------------

def update_catalog(timing: pd.DataFrame) -> None:
    """Overwrite the catalog's start_datetime / end_datetime / peak_hour with the measured values (America/New_York)
    for measured events; reported_only events keep their Step 2 values. Step 2 values are kept as *_catalog, NCEI
    values stay in *_ncei. Adds timing_source, timing_resolution, tc_hit_city, main_sample (= not reported_only).
    Other window-based catalog attributes (rain totals, impacts, overlaps) still use the Step 2 window."""
    ev = pd.read_parquet(EVENTS, engine="pyarrow")
    print(f"\nWARNING: overwriting {EVENTS.name} and {EVENTS_CSV.name} start/end/peak with measured timing")
    for c in CATALOG_TIME_COLS:
        if f"{c}_catalog" not in ev.columns:
            ev[f"{c}_catalog"] = ev[c]
    ev = ev.drop(columns=[c for c in ("timing_source", "timing_resolution", "tc_hit_city", "main_sample")
                          if c in ev.columns])
    t = timing.set_index("event_id")
    ev = ev.join(t[["timing_source", "timing_resolution", "tc_hit_city", "main_sample"]], on="event_id")
    assert ev["timing_source"].notna().all(), "catalog event missing from the timing table"
    meas = ev["main_sample"].to_numpy()
    for c, n in zip(CATALOG_TIME_COLS, ("start_measured", "end_measured", "peak_measured")):
        ev[c] = ev[f"{c}_catalog"].where(~meas, ev["event_id"].map(t[n]))
        assert str(ev[c].dt.tz) == NY, f"{c} tz is wrong"
    ev["duration_hours"] = (ev["end_datetime"] - ev["start_datetime"]).dt.total_seconds() / 3600
    ev.to_parquet(EVENTS, index=False, engine="pyarrow")
    ev.to_csv(EVENTS_CSV, index=False)
    back = pd.read_parquet(EVENTS, engine="pyarrow")
    print(f"catalog rewritten: {len(back)} events x {back.shape[1]} cols; measured times for {int(back['main_sample'].sum())}; "
          f"start tz {back['start_datetime'].dt.tz}; NaN start {int(back['start_datetime'].isna().sum())}")


# ---------------- validation and report ----------------

def report(timing, ev, store, extra_rows, sens_rows, zone_ids, zone_bor) -> None:
    pd.set_option("display.width", 220, "display.max_columns", 30, "display.max_colwidth", 60)
    print("\n===== VALIDATION: zone-hours table =====")
    con = duckdb.connect()
    zh = OUT_ZONE_HOURS.as_posix()
    print(con.sql(f"""select count(*) as n_rows, count(distinct event_id) as n_events,
                     min(datetime_hour) as min_hour, max(datetime_hour) as max_hour,
                     count(distinct pu_zone_id) as n_zones from read_parquet('{zh}')""").df().to_string())
    dup = con.sql(f"""select count(*) from (select event_id, pu_zone_id, datetime_hour, count(*) n
                      from read_parquet('{zh}') group by all having n > 1)""").fetchone()[0]
    print(f"duplicate (event_id, pu_zone_id, datetime_hour) keys: {dup}")
    bad = con.sql(f"""select count(*) from (select event_id from read_parquet('{zh}') group by event_id
                      having count(distinct pu_zone_id) <> 263)""").fetchone()[0]
    print(f"events without all 263 zones: {bad}")
    nodur = con.sql(f"""select count(*) from (select event_id, pu_zone_id from read_parquet('{zh}')
                        where zone_exposed group by all having sum(case when phase = 'during' then 1 else 0 end) = 0)""").fetchone()[0]
    print(f"exposed event-zones with 0 'during' hours: {nodur}")
    print(con.sql(f"""select timing_source, phase, count(*) n from read_parquet('{zh}') group by all order by 1, 2""").df().to_string())
    print(con.sql(f"""select sum(weather_missing::int) n_weather_missing, sum(exposed_hour::int) n_exposed_hours,
                     sum(n_flood_311) n311, sum(warning_active::int) n_warning_rows from read_parquet('{zh}')""").df().to_string())

    print("\n===== counts by timing_source / hazard =====")
    print(pd.crosstab(timing["event_type_primary"], timing["timing_source"], margins=True).to_string())

    print("\n===== ncei_gap_hours (peak_measured - NCEI begin) by hazard =====")
    g = timing[timing["ncei_gap_hours"].notna()].groupby("event_type_primary")["ncei_gap_hours"]
    print(g.describe(percentiles=[.1, .25, .5, .75, .9]).round(1).to_string())
    print("ncei_overlap (zone-source runs overlapping NCEI window +-2h):")
    print(pd.crosstab(timing["event_type_primary"], timing["ncei_overlap"].astype(str)).to_string())

    print("\n===== reported_only events =====")
    ro = timing[timing["timing_source"] == "reported_only"]
    print(ro[["event_id", "event_type_primary", "start_ncei", "end_ncei", "reported_only_reason"]].to_string())

    print("\n===== Ida =====")
    ida = ev[ev["atcf_id"] == "AL092021"].iloc[0]["event_id"]
    ti = timing[timing["event_id"] == ida].iloc[0]
    print(ti[["event_id", "timing_source", "start_measured", "end_measured", "peak_measured", "n_zones_exposed",
              "start_ncei", "ncei_gap_hours", "first_warning_issued", "warning_to_onset_hours",
              "flood311_lag_hours_median"]].to_string())
    s = store[ida]
    lk = pd.read_csv(RAW / "taxi_zones" / "taxi_zone_lookup.csv").set_index("LocationID")["Borough"]
    z = pd.DataFrame({"zone": zone_ids, "borough": lk.reindex(zone_ids).to_numpy(), "onset": s["onset"]})
    z = z[z["onset"] >= 0].copy()
    z["onset_ts"] = hours_to_ny(z["onset"].to_numpy()).to_numpy()
    print(z.groupby("borough")["onset_ts"].agg(["count", "min", "median", "max"]).to_string())

    # 311 check: complaints by hour relative to each exposed zone's own onset, pooled over rain events.
    # Correct onsets show a jump at h = 0 over the pre-onset baseline. (A "first complaint after onset - pad"
    # lag is not used: it mostly picks up baseline complaints in the pad and reads as negative lags.)
    print("\n===== 311 flood complaints by hours_from_zone_onset (exposed zones; tropical/flash flood/thunderstorm) =====")
    rain_ids = timing.loc[(timing["timing_source"] == "mrms_zone") &
                          timing["event_type_primary"].isin(LAG_311_TYPES), "event_id"].tolist()
    h311 = con.sql(f"""select cast(hours_from_zone_onset as int) as h, sum(n_flood_311) as n
                       from read_parquet('{zh}') where zone_exposed and hours_from_zone_onset between -12 and 12
                       and list_contains(?, event_id) group by 1 order by 1""", params=[rain_ids]).df()
    print(h311.set_index("h")["n"].to_string())
    base = h311.loc[h311["h"].between(-12, -4), "n"].mean()
    post = h311.loc[h311["h"].between(1, 3), "n"].mean()
    print(f"mean complaints/hour: baseline h in [-12,-4] {base:.0f}; h in [1,3] {post:.0f}; ratio {post / base:.1f}")
    print("per-event median 311 lag (first complaint in [onset-12h, end+12h); descriptive only):")
    print(timing["flood311_lag_hours_median"].describe().round(2).to_string())

    # Onset = start of the first hour >= 2.5 mm/h (light rain, hour-beginning label); FF/SV warnings follow
    # heavy rain and carry minute times, so small negative values are expected, not a timing error.
    print("\n===== VTEC: first warning issue vs borough measured onset (hours; + = warning BEFORE onset) =====")
    vr = pd.DataFrame([x for x in extra_rows if x["kind"] == "vtec"])
    if len(vr):
        print(vr.groupby("phen")["lag"].describe(percentiles=[.1, .25, .5, .75, .9]).round(1).to_string())
    print("event-level warning_to_onset_hours (start_measured vs catalog first_warning_issued):")
    print(timing.groupby("event_type_primary")["warning_to_onset_hours"].describe().round(1).to_string())

    print("\n===== Sensitivity: tropical events, 7.6 mm/h vs 2.5 mm/h =====")
    print(pd.DataFrame(sens_rows).to_string())

    print("\n===== Proposed catalog overwrite: diff vs current start/end/peak (hours) =====")
    m = ev[["event_id", "start_datetime", "end_datetime", "peak_hour"]].merge(
        timing[["event_id", "timing_source", "start_measured", "end_measured", "peak_measured"]], on="event_id")
    meas = m[m["timing_source"] != "reported_only"].copy()
    for c, n in (("start_datetime", "start_measured"), ("end_datetime", "end_measured"), ("peak_hour", "peak_measured")):
        d = (meas[n] - meas[c]).dt.total_seconds() / 3600
        print(f"{c}: n compared {d.notna().sum()}; changed {int((d.abs() > 0).sum())}; "
              f"|diff|>=1h {int((d.abs() >= 1).sum())}; >=6h {int((d.abs() >= 6).sum())}; "
              f">=24h {int((d.abs() >= 24).sum())}; quantiles(h) "
              f"{d.quantile([0, .1, .25, .5, .75, .9, 1]).round(1).tolist()}; "
              f"measured later {int((d > 0).sum())} / earlier {int((d < 0).sum())}")
    print(f"reported_only events (current start/end/peak would be kept as-is, flagged): {int((m['timing_source'] == 'reported_only').sum())}")


if __name__ == "__main__":
    main()
