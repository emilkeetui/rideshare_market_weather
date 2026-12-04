# ============================================================
# Script: download_asos.py
# Purpose: Download hourly-resolution ASOS/METAR station observations
#          (temperature, wind speed, gust, 1-hour precip, visibility) for
#          the four NYC-area stations, spanning the Ida analysis window.
#          Used downstream by define_event_windows.py to derive the storm
#          window from observed weather rather than from memory, per
#          CLAUDE.md ("Do not hardcode Ida's timeline from memory").
# Inputs: none (pulls from the Iowa State IEM ASOS archive, public CGI)
# Outputs: raw_data/weather/asos/asos_nyc_2021.csv
# Source: https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py
#         Stations: KNYC (Central Park), KLGA, KJFK, KEWR
#         Request window: 2021-08-14 00:00 UTC -> 2021-10-01 00:00 UTC
#         Data vars: tmpf, sknt, gust, p01i, vsby ; tz=UTC
#         Access date: 2026-08-29
# Author: EK  Date: 2026-08-29
# Update 2026-12-02: optional --start/--end/--out. With no arguments the
#          behavior is unchanged (single 2021 request -> asos_nyc_2021.csv).
#          With --start/--end the request is split one station-year at a
#          time (IEM pacing) and written to --out under raw_data/weather/asos/.
#          Used by the NYC disaster catalog (build_disaster_catalog.py).
# ============================================================

import argparse
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT_ROOT / "raw_data" / "weather" / "asos"
OUTPUT_PATH = OUTPUT_DIR / "asos_nyc_2021.csv"

STATIONS = ["KNYC", "KLGA", "KJFK", "KEWR"]

BASE_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"

# Window covers the pre/during/post Ida windows with buffer on both ends.
# Timestamps returned are UTC (tz=Etc/UTC below) -- converted to
# America/New_York exactly once, downstream in define_event_windows.py.
PARAMS = {
    "data": "tmpf,sknt,gust,p01i,vsby",
    "year1": "2021", "month1": "8", "day1": "14",
    "year2": "2021", "month2": "10", "day2": "1",
    "tz": "Etc/UTC",
    "format": "onlycomma",
    "latlon": "no",
    "elev": "no",
    "missing": "M",
    "trace": "0.0001",
    "direct": "no",
    "report_type": "3",  # hourly (routine + specials); avoids 1-min noise
}


def build_url() -> str:
    station_qs = "&".join(f"station={s}" for s in STATIONS)
    param_qs = "&".join(f"{k}={v}" for k, v in PARAMS.items())
    return f"{BASE_URL}?{station_qs}&{param_qs}"


def download_range(start: date, end: date, out_name: str) -> None:
    """One request per station-year; timestamps stay UTC (tz=Etc/UTC)."""
    out_path = OUTPUT_DIR / out_name
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and out_path.stat().st_size > 0:
        print(f"SKIP: {out_path} already exists ({out_path.stat().st_size:,} bytes).")
        return
    tmp_dest = out_path.with_suffix(".csv.part")
    header_written = False
    n_rows = 0
    with open(tmp_dest, "w", encoding="utf-8", newline="") as fout:
        for station in STATIONS:
            for year in range(start.year, end.year + 1):
                y_start = max(start, date(year, 1, 1))
                y_end = min(end, date(year + 1, 1, 1))
                if y_start >= y_end:
                    continue
                params = dict(PARAMS)
                params.update({
                    "year1": y_start.year, "month1": y_start.month, "day1": y_start.day,
                    "year2": y_end.year, "month2": y_end.month, "day2": y_end.day,
                })
                qs = "&".join(f"{k}={v}" for k, v in params.items())
                url = f"{BASE_URL}?station={station}&{qs}"
                print(f"GET  {station} {y_start} -> {y_end}")
                req = urllib.request.Request(url, headers={
                    "User-Agent": "fhv-extreme-weather-research/1.0 (academic; emilkeetui1996@gmail.com)"})
                for attempt in range(6):
                    try:
                        with urllib.request.urlopen(req, timeout=300) as resp:
                            lines = resp.read().decode("utf-8", errors="replace").splitlines()
                        break
                    except urllib.error.HTTPError as e:
                        if e.code not in (429, 503) or attempt == 5:
                            raise
                        wait = 30 * (attempt + 1)
                        print(f"  HTTP {e.code}; backing off {wait}s")
                        time.sleep(wait)
                # skip IEM comment/blank lines; keep a single header
                lines = [ln for ln in lines if ln.strip() and not ln.startswith("#")]
                if not lines:
                    print(f"  WARNING: empty response for {station} {year}")
                    continue
                if not header_written:
                    fout.write(lines[0] + "\n")
                    header_written = True
                for ln in lines[1:]:
                    fout.write(ln + "\n")
                n_rows += len(lines) - 1
                time.sleep(5.0)  # be polite to IEM (it returns 429 on rapid requests)
    if n_rows < 1000:
        tmp_dest.unlink()
        raise RuntimeError(f"ASOS download suspiciously small ({n_rows} rows)")
    tmp_dest.replace(out_path)
    print(f"DONE {out_path.name}: {n_rows:,} rows, {out_path.stat().st_size:,} bytes")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", help="YYYY-MM-DD (UTC); enables multi-year mode")
    ap.add_argument("--end", help="YYYY-MM-DD (UTC, exclusive)")
    ap.add_argument("--out", help="output file name under raw_data/weather/asos/")
    args = ap.parse_args()
    if args.start or args.end or args.out:
        if not (args.start and args.end and args.out):
            ap.error("--start, --end and --out must be given together")
        download_range(date.fromisoformat(args.start), date.fromisoformat(args.end), args.out)
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if OUTPUT_PATH.exists():
        print(f"SKIP: {OUTPUT_PATH} already exists "
              f"({OUTPUT_PATH.stat().st_size:,} bytes). Not re-downloading.")
        return

    url = build_url()
    print(f"GET  {url}")
    print(f"  -> {OUTPUT_PATH}")

    tmp_dest = OUTPUT_PATH.with_suffix(".csv.part")
    urllib.request.urlretrieve(url, tmp_dest)

    size = tmp_dest.stat().st_size
    if size < 1000:
        # A too-small response usually means the CGI returned an error page,
        # not data -- fail loudly rather than leaving a bad file in place.
        text = tmp_dest.read_text(errors="replace")[:500]
        tmp_dest.unlink()
        raise RuntimeError(
            f"ASOS response suspiciously small ({size} bytes). "
            f"First 500 chars:\n{text}"
        )

    tmp_dest.replace(OUTPUT_PATH)
    print(f"DONE {OUTPUT_PATH.name}: {size:,} bytes")

    with open(OUTPUT_PATH, "r") as f:
        header = f.readline().strip()
        n_lines = sum(1 for _ in f) + 1
    print(f"Header: {header}")
    print(f"Rows (incl. header): {n_lines:,}")


if __name__ == "__main__":
    sys.exit(main())
