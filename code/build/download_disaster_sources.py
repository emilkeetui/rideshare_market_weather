# ============================================================
# Script: download_disaster_sources.py
# Purpose: Download the public records used to build the NYC weather-disaster
#          event catalog (2019 -> today): NCEI Storm Events, OpenFEMA, NHC
#          HURDAT2 + IBTrACS tracks, GHCN-Daily, CO-OPS water levels, NYC 311
#          flooding complaints, IEM NWS watch/warning (VTEC) history, CPI-U.
#          Every download is resume-safe (existing non-empty file is skipped),
#          prints URL / target / bytes, and is logged to the manifest.
# Inputs: none (public HTTP endpoints below)
# Outputs: raw_data/disasters/{storm_events,openfema,tc_tracks,nws_vtec,cpi}/
#          raw_data/weather/{ghcnd,coops}/
#          raw_data/flooding/nyc311/
#          clean_data/disaster_download_manifest.csv  (appended)
# Sources / endpoints (checked 2026-12-02):
#   Storm Events  https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/
#   OpenFEMA      https://www.fema.gov/api/open/{v2,v3}/  (DisasterDeclarationsSummaries v2,
#                 NfipClaims v3, HousingAssistanceOwners/Renters v2,
#                 PublicAssistanceFundedProjectsDetails v2)
#   HURDAT2       https://www.nhc.noaa.gov/data/hurdat/
#   IBTrACS       https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/
#   GHCN-Daily    https://www.ncei.noaa.gov/access/services/data/v1  (USW00094728 Central Park,
#                 USW00014732 LaGuardia, USW00094789 JFK)
#   CO-OPS        https://api.tidesandcurrents.noaa.gov/api/prod/datagetter  (The Battery 8518750)
#   NYC 311       https://data.cityofnewyork.us/resource/erm2-nwe9  (Socrata)
#   IEM VTEC      https://mesonet.agron.iastate.edu/json/vtec_events_byugc.py
#   CPI-U         https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL
# Timezones: raw files are stored as delivered. Storm Events times are LOCAL to
#          the CZ_TIMEZONE field, CO-OPS/VTEC/ASOS are requested in GMT/UTC, 311 is
#          NYC local. All conversion to America/New_York happens in
#          build_disaster_catalog.py, once.
# Usage:   python download_disaster_sources.py --source {storm_events,openfema,
#          tc_tracks,nws_vtec,ghcnd,coops,nyc311,cpi,all}
# Access date: 2026-12-02
# Author: EK  Date: 2026-12-02
# ============================================================

import argparse
import csv
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIS = PROJECT_ROOT / "raw_data" / "disasters"
RAW_WX = PROJECT_ROOT / "raw_data" / "weather"
RAW_FLOOD = PROJECT_ROOT / "raw_data" / "flooding"
MANIFEST = PROJECT_ROOT / "clean_data" / "disaster_download_manifest.csv"

START_DATE = date(2019, 1, 1)
TODAY = date.today()
UA = {"User-Agent": "fhv-extreme-weather-research/1.0 (academic; emilkeetui1996@gmail.com)"}

NYC_COUNTY_FIPS5 = ["36005", "36047", "36061", "36081", "36085"]   # Bronx, Kings, NY, Queens, Richmond
NYC_COUNTY_FIPS3 = [c[2:] for c in NYC_COUNTY_FIPS5]
NYC_COUNTY_NAMES = ["Bronx (County)", "Kings (County)", "New York (County)",
                    "Queens (County)", "Richmond (County)"]
GHCN_STATIONS = "USW00094728,USW00014732,USW00094789"
BATTERY_STATION = "8518750"
STORM_EVENTS_URL = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
HURDAT_URL = "https://www.nhc.noaa.gov/data/hurdat/"
IBTRACS_URL = ("https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-"
               "ibtracs/v04r01/access/csv/ibtracs.last3years.list.v04r01.csv")
FEMA = "https://www.fema.gov/api/open"
SOCRATA_311 = "https://data.cityofnewyork.us/resource/erm2-nwe9"
# 311 descriptors that are real flooding (the 2026-12-02 group-by also returned
# "Flood Light Lamp ..." street-light and "Public Toilet / Flooded" rows -> excluded).
FLOOD_311_DESCRIPTORS = [
    "Sewer Backup (Use Comments) (SA)",
    "Catch Basin Clogged/Flooding (Use Comments) (SC)",
    "Street Flooding (SJ)",
    "Highway Flooding (SH)",
    "Flooding on Street",
    "Flooding on Highway",
]


# ---------- helpers ----------

def _log_manifest(source: str, url: str, path: Path) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    new = not MANIFEST.exists()
    with open(MANIFEST, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["access_time", "source", "url", "path", "bytes"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), source, url,
                    path.relative_to(PROJECT_ROOT).as_posix(), path.stat().st_size])


def _open(url: str, tries: int = 4, timeout: int = 300):
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            return urllib.request.urlopen(req, timeout=timeout)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(2 * (k + 1))
    raise RuntimeError(f"GET failed after {tries} tries: {url}\n{last}")


def get_bytes(url: str) -> bytes:
    with _open(url) as r:
        return r.read()


def fetch(url: str, path: Path, source: str, min_bytes: int = 1) -> Path:
    """Resume-safe download: skip if path exists and is non-empty."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size >= min_bytes:
        print(f"SKIP {path.name} ({path.stat().st_size:,} bytes)")
        return path
    print(f"GET  {url}\n  -> {path}")
    tmp = path.with_name(path.name + ".part")
    with _open(url) as r, open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    if tmp.stat().st_size < min_bytes:
        tmp.unlink()
        raise RuntimeError(f"Empty download: {url}")
    tmp.replace(path)
    print(f"DONE {path.name}: {path.stat().st_size:,} bytes")
    _log_manifest(source, url, path)
    return path


def write_json_resume(path: Path, source: str, url: str, records: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(records), encoding="utf-8")
    tmp.replace(path)
    print(f"DONE {path.name}: {len(records):,} records, {path.stat().st_size:,} bytes")
    _log_manifest(source, url, path)


def _have(path: Path) -> bool:
    if path.exists() and path.stat().st_size > 0:
        print(f"SKIP {path.name} ({path.stat().st_size:,} bytes)")
        return True
    return False


def fema_paged(entity_ver: str, entity: str, odata_filter: str, key: str,
               select: str | None = None, page: int = 10000,
               orderby: str = "id") -> tuple[str, list]:
    """OData paging; returns (first_url, records). PA projects have no `id` -> orderby arg."""
    out, skip, first = [], 0, None
    while True:
        qs = {"$filter": odata_filter, "$top": page, "$skip": skip, "$orderby": orderby}
        if select:
            qs["$select"] = select
        url = f"{FEMA}/{entity_ver}/{entity}?" + urllib.parse.urlencode(qs, quote_via=urllib.parse.quote, safe="$'(),")
        first = first or url
        data = json.loads(get_bytes(url))
        recs = data[key]
        out.extend(recs)
        print(f"  {entity} skip={skip}: +{len(recs):,}")
        if len(recs) < page:
            break
        skip += page
    return first, out


# ---------- sources ----------

def dl_storm_events() -> None:
    d = RAW_DIS / "storm_events"
    listing = get_bytes(STORM_EVENTS_URL).decode("utf-8", errors="replace")
    names = set(re.findall(r"StormEvents_(?:details|fatalities)-ftp_v1\.0_d\d{4}_c\d{8}\.csv\.gz", listing))
    best = {}
    for n in names:
        m = re.match(r"StormEvents_(details|fatalities)-ftp_v1\.0_d(\d{4})_c(\d{8})", n)
        kind, yr, c = m.group(1), int(m.group(2)), m.group(3)
        if START_DATE.year <= yr <= TODAY.year:
            if (kind, yr) not in best or c > best[(kind, yr)][0]:
                best[(kind, yr)] = (c, n)
    for (kind, yr), (_, n) in sorted(best.items()):
        fetch(STORM_EVENTS_URL + n, d / n, "storm_events", min_bytes=100)
    fetch(STORM_EVENTS_URL + "Storm-Data-Export-Format.pdf", d / "Storm-Data-Export-Format.pdf",
          "storm_events", min_bytes=100)


def dl_openfema() -> None:
    d = RAW_DIS / "openfema"
    # 1. declarations: NY, incident began 2019+, excluding COVID/Biological
    f_dds = d / "disaster_declarations_ny.json"
    if not _have(f_dds):
        flt = ("state eq 'NY' and incidentBeginDate ge '2019-01-01T00:00:00.000z' "
               "and incidentType ne 'Biological'")
        url, recs = fema_paged("v2", "DisasterDeclarationsSummaries", flt, "DisasterDeclarationsSummaries")
        write_json_resume(f_dds, "openfema", url, recs)
    dds = json.loads(f_dds.read_text(encoding="utf-8"))
    nums = sorted({r["disasterNumber"] for r in dds if r.get("fipsCountyCode") in NYC_COUNTY_FIPS3})
    print(f"NYC-county declarations since 2019 (non-biological): {nums}")

    # 2. NFIP claims v3 (v2 FimaNfipClaims is frozen; the dataset is NfipClaims v3)
    f_nfip = d / "nfip_claims_nyc.json"
    if not _have(f_nfip):
        counties = ",".join(f"'{c}'" for c in NYC_COUNTY_FIPS5)
        flt = f"countyCode in ({counties}) and dateOfLoss ge '2019-01-01T00:00:00.000z'"
        sel = ("dateOfLoss,yearOfLoss,countyCode,floodEvent,eventDesignationNumber,causeOfDamage,"
               "netBuildingPaymentAmount,netContentsPaymentAmount,netIccPaymentAmount,"
               "amountPaidOnBuildingClaim,amountPaidOnContentsClaim,amountPaidOnIncreasedCostOfComplianceClaim,"
               "buildingDamageAmount,contentsDamageAmount,waterDepth,ratedFloodZone,occupancyType,"
               "basementEnclosureCrawlspaceType,reportedZipCode,censusGeoid,latitude,longitude,asOfDate,id")
        url, recs = fema_paged("v3", "NfipClaims", flt, "NfipClaims", select=sel)
        write_json_resume(f_nfip, "openfema", url, recs)

    # 3. IHP (owners/renters, zip-level) and PA projects, for the NYC-county declarations
    for ent, key, fname in (("HousingAssistanceOwners", "HousingAssistanceOwners", "ihp_owners_ny.json"),
                            ("HousingAssistanceRenters", "HousingAssistanceRenters", "ihp_renters_ny.json")):
        f = d / fname
        if _have(f):
            continue
        recs_all, url0 = [], None
        for n in nums:
            url, recs = fema_paged("v2", ent, f"disasterNumber eq {n} and state eq 'NY'", key)
            url0 = url0 or url
            recs_all.extend(recs)
        write_json_resume(f, "openfema", url0 or "", recs_all)
    f_pa = d / "pa_projects_ny.json"
    if not _have(f_pa):
        recs_all, url0 = [], None
        for n in nums:
            url, recs = fema_paged("v2", "PublicAssistanceFundedProjectsDetails",
                                   f"disasterNumber eq {n} and stateAbbreviation eq 'NY'",
                                   "PublicAssistanceFundedProjectsDetails", orderby="gmProjectId")
            url0 = url0 or url
            recs_all.extend(recs)
        write_json_resume(f_pa, "openfema", url0 or "", recs_all)


def _hurdat_pick(listing: str) -> str:
    """Latest Atlantic HURDAT2 file: hurdat2-1851-<lastyear>-<mmddyy|mmddyyyy>.txt."""
    cands = []
    for yr, stamp in re.findall(r"hurdat2-1851-(\d{4})-(\d{6,8})\.txt", listing):
        mm, dd = int(stamp[:2]), int(stamp[2:4])
        yy = int(stamp[4:]) if len(stamp) == 8 else 2000 + int(stamp[4:])
        cands.append((int(yr), yy, mm, dd, f"hurdat2-1851-{yr}-{stamp}.txt"))
    if not cands:
        raise RuntimeError("No HURDAT2 Atlantic file found in listing")
    return max(cands)[-1]


def dl_tc_tracks() -> None:
    d = RAW_DIS / "tc_tracks"
    name = _hurdat_pick(get_bytes(HURDAT_URL).decode("utf-8", errors="replace"))
    print(f"Latest HURDAT2: {name}")
    fetch(HURDAT_URL + name, d / name, "tc_tracks", min_bytes=1000)
    fetch(IBTRACS_URL, d / "ibtracs.last3years.list.v04r01.csv", "tc_tracks", min_bytes=1000)


def dl_ghcnd() -> None:
    qs = urllib.parse.urlencode({
        "dataset": "daily-summaries", "stations": GHCN_STATIONS,
        "dataTypes": "PRCP,SNOW,SNWD,TMAX,TMIN,AWND,WSF2,WSF5",
        "startDate": START_DATE.isoformat(), "endDate": TODAY.isoformat(),
        "units": "metric", "format": "csv"}, safe=",")
    fetch("https://www.ncei.noaa.gov/access/services/data/v1?" + qs,
          RAW_WX / "ghcnd" / "ghcnd_nyc_stations_2019_today.csv", "ghcnd", min_bytes=1000)


def dl_coops() -> None:
    d = RAW_WX / "coops"
    # <=1 year per request for hourly products; use half-year chunks. time_zone=gmt.
    chunks = []
    for y in range(START_DATE.year, TODAY.year + 1):
        chunks += [(date(y, 1, 1), date(y, 6, 30)), (date(y, 7, 1), date(y, 12, 31))]
    for a, b in chunks:
        if a > TODAY:
            continue
        b = min(b, TODAY)
        for product, tag in (("hourly_height", "obs"), ("predictions", "pred")):
            qs = {"product": product, "application": "fhv_extreme_weather",
                  "begin_date": a.strftime("%Y%m%d"), "end_date": b.strftime("%Y%m%d"),
                  "datum": "MHHW", "station": BATTERY_STATION, "time_zone": "gmt",
                  "units": "metric", "format": "csv"}
            if product == "predictions":
                qs["interval"] = "h"
            url = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter?" + urllib.parse.urlencode(qs)
            fetch(url, d / f"battery_{tag}_{a:%Y%m%d}_{b:%Y%m%d}.csv", "coops", min_bytes=100)
            time.sleep(0.5)


def dl_nyc311() -> None:
    path = RAW_FLOOD / "nyc311" / "nyc311_flooding_2019_today.csv"
    if _have(path):
        return
    descr = ",".join("'" + x.replace("'", "''") + "'" for x in FLOOD_311_DESCRIPTORS)
    where = (f"descriptor in ({descr}) and created_date >= '{START_DATE.isoformat()}T00:00:00'")
    cols = ("unique_key,created_date,closed_date,complaint_type,descriptor,borough,incident_zip,"
            "community_board,latitude,longitude")
    page, offset, header, n = 50000, 0, None, 0
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        while True:
            qs = urllib.parse.urlencode({"$select": cols, "$where": where, "$order": "created_date,unique_key",
                                         "$limit": page, "$offset": offset}, quote_via=urllib.parse.quote, safe="$(),'")
            url = f"{SOCRATA_311}.csv?{qs}"
            lines = get_bytes(url).decode("utf-8", errors="replace").splitlines()
            if not lines:
                break
            if header is None:
                header = lines[0]
                f.write(header + "\n")
            body = lines[1:]
            # multi-line quoted fields are not selected, so splitlines is safe here
            f.writelines(ln + "\n" for ln in body)
            n += len(body)
            print(f"  311 offset={offset}: +{len(body):,} (total {n:,})")
            if len(body) < page:
                break
            offset += page
    if n == 0:
        tmp.unlink()
        raise RuntimeError("311 download returned no rows")
    tmp.replace(path)
    print(f"DONE {path.name}: {n:,} rows, {path.stat().st_size:,} bytes")
    _log_manifest("nyc311", f"{SOCRATA_311}.csv ($where={where})", path)


def nyc_zone_ugcs() -> list[str]:
    """NYC forecast-zone UGCs, derived from Storm Events zone (CZ_TYPE='Z') records."""
    import pandas as pd
    files = sorted((RAW_DIS / "storm_events").glob("StormEvents_details-*.csv.gz"))
    if not files:
        raise RuntimeError("Run --source storm_events first (zone UGCs are derived from it)")
    pat = r"MANHATTAN|NEW YORK|BRONX|KINGS|BROOKLYN|QUEENS|RICHMOND|STATEN"
    seen = {}
    for p in files:
        df = pd.read_csv(p, usecols=["STATE", "CZ_TYPE", "CZ_FIPS", "CZ_NAME"], dtype=str, compression="gzip")
        df = df[(df.STATE == "NEW YORK") & (df.CZ_TYPE == "Z") & df.CZ_NAME.str.upper().str.contains(pat, na=False)]
        for fips, name in zip(df.CZ_FIPS, df.CZ_NAME):
            seen[f"NYZ{int(fips):03d}"] = name
    print("NYC zone UGCs derived from Storm Events:")
    for u, n in sorted(seen.items()):
        print(f"  {u}  {n}")
    return sorted(seen)


def dl_nws_vtec() -> None:
    d = RAW_DIS / "nws_vtec"
    ugcs = [f"NYC{c[2:]}" for c in NYC_COUNTY_FIPS5] + nyc_zone_ugcs()
    for ugc in ugcs:
        for y in range(START_DATE.year, TODAY.year + 1):
            sts = f"{y}-01-01T00:00:00Z"
            ets = f"{min(date(y + 1, 1, 1), TODAY).isoformat()}T23:59:59Z" if y == TODAY.year else f"{y + 1}-01-01T00:00:00Z"
            qs = urllib.parse.urlencode({"ugc": ugc, "sts": sts, "ets": ets}, safe=":")
            fetch(f"https://mesonet.agron.iastate.edu/json/vtec_events_byugc.py?{qs}",
                  d / f"vtec_{ugc}_{y}.json", "nws_vtec", min_bytes=10)
            time.sleep(0.5)


def dl_cpi() -> None:
    fetch("https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL",
          RAW_DIS / "cpi" / "CPIAUCSL.csv", "cpi", min_bytes=100)


SOURCES = {"storm_events": dl_storm_events, "openfema": dl_openfema, "tc_tracks": dl_tc_tracks,
           "ghcnd": dl_ghcnd, "coops": dl_coops, "cpi": dl_cpi, "nyc311": dl_nyc311,
           "nws_vtec": dl_nws_vtec}   # nws_vtec last: needs storm_events


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, choices=[*SOURCES, "all"])
    args = ap.parse_args()
    todo = list(SOURCES) if args.source == "all" else [args.source]
    for s in todo:
        print(f"\n===== {s} =====")
        SOURCES[s]()


if __name__ == "__main__":
    sys.exit(main())
