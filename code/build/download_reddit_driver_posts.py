# ============================================================
# Script: download_reddit_driver_posts.py
# Purpose: Download NYC-related posts from r/uberdrivers and r/lyftdrivers,
#          2019-01 onward, from the Arctic Shift Reddit archive. Used to date what NYC drivers saw in the
#          Uber/Lyft apps (rate card vs upfront pay, surge as x or "+$",
#          rider fare visibility). Raw download only; flags and parsing are
#          in build_reddit_pay_evidence.py.
# Inputs: none (pulls from the Arctic Shift API)
# Outputs: raw_data/reddit/arctic_shift/posts_nyc_or_image/{sub}_{YYYY-MM}.jsonl
#          raw_data/reddit/arctic_shift/failed_listing.csv  (sub, month, what)
#          One JSON record per line; author fields are dropped.
# Source: Arctic Shift  https://arctic-shift.photon-reddit.com/api
#         Access date: 2026-12-04
# Notes:  Rate limit (probed 2026-12-04): a 60 s window, reported in the
#         `x-ratelimit-reset` header (seconds to reset). Server-side text
#         searches (title=/selftext=/body=) get only ~2-3 calls per window
#         through, which made the original per-term design (~45 calls per
#         sub-month, ~70-100 h) infeasible. Plain listings get ~7-10 through.
#         So: page through ALL posts of a sub-month with no text filter and
#         keep, locally, those whose title/selftext matches NYC_RE OR that
#         carry an image (screenshots of the driver app, NYC or not; EK,
#         2026-12-04). "Image" = a gallery or a direct image link; link
#         posts whose only image is a preview thumbnail (news articles,
#         videos) are not images here. posts/ holds 3 NYC-only pilot months
#         (2021-01..03) from before the image rule and is not read. Comments are
#         not collected (scope set by EK, 2026-12-04: posts only, r/uberdrivers
#         and r/lyftdrivers only). comments/uberdrivers_2021-01.jsonl is a
#         leftover from an earlier thread-fetching pilot and is not read.
#         Never fields= (names such as is_gallery are rejected). limit must be
#         1-100; paginate with after=<last created_utc + 1>. Refusals come
#         back fast as HTTP 422 "Timeout. Maybe slow down a bit" or "Too many
#         requests"; calls are paced MIN_INTERVAL_S apart, and on a refusal we
#         wait out the window and retry.
#         `created_utc` is epoch seconds UTC and is stored untouched;
#         convert to America/New_York in build_reddit_pay_evidence.py.
# Author: EK  Date: 2026-12-04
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
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT_ROOT / "raw_data" / "reddit" / "arctic_shift"
POSTS_DIR = OUTPUT_DIR / "posts_nyc_or_image"
# failed.csv holds rows from the abandoned per-term design; the hook blocks
# deleting it, so this design logs to its own file.
FAILED_CSV = OUTPUT_DIR / "failed_listing.csv"

BASE_URL = "https://arctic-shift.photon-reddit.com/api"

SUBREDDITS = ["uberdrivers", "lyftdrivers"]
NYC_TERMS = ["NYC", "New York", "TLC", "Queens", "Brooklyn", "Bronx", "Manhattan",
             "Staten Island", "JFK", "LaGuardia", "LGA"]
# Word boundaries keep the short acronyms (TLC, JFK, LGA, NYC) from matching inside words.
NYC_RE = re.compile(r"\b(?:%s)\b" % "|".join(re.escape(t) for t in NYC_TERMS), re.IGNORECASE)
IMAGE_HOSTS = ("i.redd.it", "i.imgur.com")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif")
FIRST_MONTH = "2019-01"
LAST_MONTH = "2026-11"
# ~7 calls pass per 60 s window, so space call starts to stay under it rather
# than burst and lose a whole window to each refusal.
MIN_INTERVAL_S = 8.5
USER_AGENT = "fhv-extreme-weather-research/1.0 (academic research; Reddit archive search)"
MAX_TRIES = 6
FALLBACK_WAIT_S = 30  # when a refusal carries no x-ratelimit-reset header
PAGE_LIMIT = 100


class ParamError(RuntimeError):
    """The API rejected our parameters: a bug, never retried."""


class Stats:
    def __init__(self):
        self.calls = 0      # successful calls
        self.refused = 0    # rate-limit refusals (each later retried)
        self.seconds = 0.0  # wall time incl. sleeps and rate-limit waits

    @property
    def mean_s(self):
        return self.seconds / self.calls if self.calls else 0.0


STATS = Stats()
_last_call = 0.0


def pace() -> None:
    global _last_call
    time.sleep(max(0.0, _last_call + MIN_INTERVAL_S - time.time()))
    _last_call = time.time()


def months_between(start: str, end: str) -> list[str]:
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def next_month_start(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{y + 1:04d}-01-01" if m == 12 else f"{y:04d}-{m + 1:02d}-01"


def reset_wait(headers) -> float:
    try:
        return float(headers.get("x-ratelimit-reset")) + 1
    except (TypeError, ValueError):
        return FALLBACK_WAIT_S


def api_get(endpoint: str, params: dict):
    """One API call; on a rate-limit refusal, wait until the window resets and
    retry, up to MAX_TRIES. Returns the data list, or None if every try failed."""
    url = f"{BASE_URL}/{endpoint}/search?{urllib.parse.urlencode(params)}"
    t0 = time.time()
    for attempt in range(MAX_TRIES):
        err = None
        wait = FALLBACK_WAIT_S
        pace()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=120) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                wait = reset_wait(resp.headers)
            if payload.get("error") is None and payload.get("data") is not None:
                data = payload["data"]
            else:
                err = str(payload.get("error"))
        except urllib.error.HTTPError as e:
            # The API sends its errors (incl. "Timeout. Maybe slow down a bit")
            # as a JSON body on a 4xx/5xx status; read it.
            try:
                err = str(json.loads(e.read().decode("utf-8")).get("error"))
            except Exception:
                err = f"HTTP {e.code}"
            wait = reset_wait(e.headers)
            if e.code == 403:
                raise ParamError(f"HTTP 403 (blocked) for {url}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            err = f"network: {e}"
        if err is None:
            STATS.calls += 1
            STATS.seconds += time.time() - t0
            return data
        # Rate-limit refusals come back as "Timeout. Maybe slow down a bit" or
        # "Too many requests" (both in <1 s); anything else is a parameter bug.
        if not any(s in err.lower() for s in ("timeout", "too many requests")) \
                and not err.startswith(("HTTP", "network")):
            raise ParamError(f"API error '{err}' for {url}")
        STATS.refused += 1
        if attempt < MAX_TRIES - 1:
            time.sleep(wait)
    STATS.seconds += time.time() - t0
    print(f"    FAILED after {MAX_TRIES} tries ({err}): {url}", flush=True)
    return None


def list_posts(sub: str, month: str):
    """Page through every post of one sub-month (no text filter). Returns
    (records, ok). Date-form after/before are read by the API as UTC midnight."""
    after = f"{month}-01"
    before = next_month_start(month)
    records = []
    while True:
        data = api_get("posts", {"subreddit": sub, "after": after,
                                 "before": before, "limit": PAGE_LIMIT, "sort": "asc"})
        if data is None:
            return records, False
        records.extend(data)
        if len(data) < PAGE_LIMIT:
            return records, True
        after = int(data[-1]["created_utc"]) + 1  # epoch seconds UTC


def strip_authors(rec: dict) -> dict:
    return {k: v for k, v in rec.items()
            if not k.startswith("author") and k != "link_author"}


def is_nyc(rec: dict) -> bool:
    return bool(NYC_RE.search(f"{rec.get('title') or ''} {rec.get('selftext') or ''}"))


def has_image(rec: dict) -> bool:
    """Gallery (incl. images inline in a text post) or a direct image link."""
    meta = rec.get("media_metadata")
    if isinstance(meta, dict) and meta:
        return True
    url = (rec.get("url") or "").lower().split("?")[0]
    return any(h in url for h in IMAGE_HOSTS) or url.endswith(IMAGE_EXTS)


def log_failure(sub: str, month: str, what: str) -> None:
    new = not FAILED_CSV.exists()
    with open(FAILED_CSV, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["sub", "month", "what"])
        w.writerow([sub, month, what])


def write_jsonl(path: Path, records: list[dict]) -> None:
    tmp = path.with_name(path.name + ".part")
    with open(tmp, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(path)


def process_month(sub: str, month: str) -> dict | None:
    posts_path = POSTS_DIR / f"{sub}_{month}.jsonl"
    if posts_path.exists():
        print(f"SKIP {sub} {month}: exists")
        return None

    calls0, t0 = STATS.calls, time.time()
    recs, complete = list_posts(sub, month)
    uniq = {r["id"]: r for r in recs}
    nyc = {i for i, r in uniq.items() if is_nyc(r)}
    img = {i for i, r in uniq.items() if has_image(r)}
    posts = {i: strip_authors(uniq[i]) for i in nyc | img}

    stats = {"sub": sub, "month": month, "listed": len(uniq), "nyc": len(nyc),
             "image": len(img), "nyc_image": len(nyc & img), "posts": len(posts),
             "bytes": 0, "calls": STATS.calls - calls0, "seconds": time.time() - t0,
             "complete": complete}
    if complete:
        write_jsonl(posts_path, list(posts.values()))
        stats["bytes"] = posts_path.stat().st_size
    else:
        log_failure(sub, month, "listing")
    print(f"{'DONE' if complete else 'INCOMPLETE'} {sub} {month}: {len(uniq)} listed, "
          f"{len(nyc)} NYC, {len(img)} image, {len(nyc & img)} both, {len(posts)} kept, "
          f"{stats['calls']} calls, {stats['seconds'] / 60:.1f} min, "
          f"refusals so far {STATS.refused}", flush=True)
    return stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subs", nargs="+", default=SUBREDDITS)
    ap.add_argument("--start", default=FIRST_MONTH)
    ap.add_argument("--end", default=LAST_MONTH)
    ap.add_argument("--pilot", action="store_true",
                    help="--subs uberdrivers --start 2021-01 --end 2021-12")
    args = ap.parse_args()
    if args.pilot:
        args.subs, args.start, args.end = ["uberdrivers"], "2021-01", "2021-12"

    POSTS_DIR.mkdir(parents=True, exist_ok=True)

    months = months_between(args.start, args.end)
    jobs = [(s, m) for s in args.subs for m in months]
    done = []
    n_posts: dict[str, int] = {}
    for i, (sub, month) in enumerate(jobs):
        st = process_month(sub, month)
        if st is None:
            continue
        done.append(st)
        n_posts[sub] = n_posts.get(sub, 0) + st["posts"]

    print("\n=== Summary ===")
    print(f"calls: {STATS.calls}   refusals (retried): {STATS.refused}   "
          f"mean seconds per call (incl. sleeps and waits): {STATS.mean_s:.2f}")
    for sub in args.subs:
        print(f"  {sub}: {n_posts.get(sub, 0)} matched posts in range")
    if done:
        n = len(done)
        print("per sub-month means: " + ", ".join(
            f"{k} {sum(d[k] for d in done) / n:.0f}"
            for k in ("listed", "nyc", "image", "nyc_image", "posts")))
        print(f"JSONL per sub-month: {sum(d['bytes'] for d in done) / n / 1e6:.2f} MB")
        calls_per = sum(d["calls"] for d in done) / len(done)
        remaining = sum(not (POSTS_DIR / f"{s}_{m}.jsonl").exists()
                        for s in SUBREDDITS
                        for m in months_between(FIRST_MONTH, LAST_MONTH))
        proj_h = calls_per * remaining * STATS.mean_s / 3600
        print(f"calls per sub-month: {calls_per:.0f}; sub-months remaining for full run: "
              f"{remaining}; projected full-run time: {proj_h:.1f} h "
              f"(assumes other subs/years look like this range)")
        print(f"failed calls (after {MAX_TRIES} tries): see {FAILED_CSV.name}")
        print(f"incomplete months: {sum(not d['complete'] for d in done)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
