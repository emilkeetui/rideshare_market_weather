# ============================================================
# Script: download_reddit_images.py
# Purpose: Save the screenshots attached to Reddit posts that mention NYC
#          or a driver-pay term, for manual review of what the Uber/Lyft
#          driver apps displayed. Files are only saved, never opened here.
# Inputs: clean_data/reddit_nyc_driver_posts.parquet  (post selection)
#         raw_data/reddit/arctic_shift/posts_nyc_or_image/*.jsonl   (image URLs)
# Outputs: raw_data/reddit/images/{post_id}_{k}.{ext}
#          raw_data/reddit/images/manifest.csv
#          (post_id, k, url, http_status, bytes, created_local)
# Source: i.redd.it / i.imgur.com / preview.redd.it, URLs from Arctic Shift
#         post records. Access date: 2026-12-04
# Notes:  Stops when the running total reaches MAX_BYTES (6 GB). Expect ~25%
#         of URLs to return 404 (image deleted on Reddit); those are logged
#         in the manifest, not retried, and skipped on a re-run.
#         created_local is America/New_York, carried from the parquet.
# Author: EK  Date: 2026-12-04
# ============================================================

import csv
import html
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PANEL = PROJECT_ROOT / "clean_data" / "reddit_nyc_driver_posts.parquet"
POSTS_DIR = PROJECT_ROOT / "raw_data" / "reddit" / "arctic_shift" / "posts_nyc_or_image"
IMG_DIR = PROJECT_ROOT / "raw_data" / "reddit" / "images"
MANIFEST = IMG_DIR / "manifest.csv"

# Raised 1 GB -> 2 GB -> 6 GB by EK (2026-12-04/05). A 200-URL sample put the
# full selection at ~4 GB (range ~3-5.5 GB), so 6 GB should not bind.
MAX_BYTES = 6_000_000_000
TIMEOUT_S = 30
SLEEP_S = 1
USER_AGENT = "fhv-extreme-weather-research/1.0 (academic research; Reddit archive search)"
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif")


def image_urls(rec: dict) -> list[str]:
    """Image URLs for one post: gallery, else direct link. Gallery URLs carry
    HTML-escaped '&amp;'. Preview thumbnails of link posts are not images here.
    Gallery images come in display order (gallery_data.items), so k in
    {post_id}_{k} matches the order a reader sees; media_metadata is an
    unordered map and only fills in ids missing from gallery_data (e.g.
    images inline in a text post)."""
    meta = rec.get("media_metadata")
    if isinstance(meta, dict) and meta:
        items = (rec.get("gallery_data") or {}).get("items") or []
        order = [it.get("media_id") for it in items if isinstance(it, dict)]
        order += [mid for mid in meta if mid not in order]
        urls = []
        for mid in order:
            item = meta.get(mid)
            u = item.get("s", {}).get("u") if isinstance(item, dict) else None
            if u:
                urls.append(html.unescape(u))
        if urls:
            return urls
    url = rec.get("url") or ""
    bare = url.lower().split("?")[0]
    if "i.redd.it" in bare or "i.imgur.com" in bare or bare.endswith(IMAGE_EXTS):
        return [url]
    return []


def ext_of(url: str) -> str:
    bare = url.lower().split("?")[0]
    for e in IMAGE_EXTS:
        if bare.endswith(e):
            return e.lstrip(".")
    return "jpg"


def fetch(url: str) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return resp.status, resp.read()


def main() -> int:
    df = pd.read_parquet(PANEL, engine="pyarrow",
                         columns=["kind", "post_id", "nyc_flag", "pay_flag", "n_images",
                                  "created_local"])
    # Image posts that mention NYC or a pay term (EK, 2026-12-04). All image
    # posts would be ~10-30 GB, mostly off-topic.
    sel = df[(df["kind"] == "post") & (df["n_images"] > 0) & (df["nyc_flag"] | df["pay_flag"])]
    wanted = dict(zip(sel["post_id"], sel["created_local"]))
    print(f"Selected {len(wanted):,} posts (image + NYC or pay term)")

    recs = {}
    for p in sorted(POSTS_DIR.glob("*.jsonl")):
        with open(p, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if str(r["id"]) in wanted:
                    recs[str(r["id"])] = r

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    new_manifest = not MANIFEST.exists()
    # Images already tried with a final 4xx are skipped on a re-run, so the
    # manifest gets one row per image rather than one per attempt.
    tried = set()
    if not new_manifest:
        with open(MANIFEST, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                s = int(row["http_status"])
                if 400 <= s < 500 and s != 429:
                    tried.add((row["post_id"], row["k"]))
    total = sum(f.stat().st_size for f in IMG_DIR.iterdir() if f.name != MANIFEST.name)
    print(f"Already on disk: {total / 1e6:,.1f} MB")
    n_ok = n_fail = n_skip = 0
    with open(MANIFEST, "a", newline="", encoding="utf-8") as mf:
        w = csv.writer(mf)
        if new_manifest:
            w.writerow(["post_id", "k", "url", "http_status", "bytes", "created_local"])
        for pid, created in wanted.items():
            for k, url in enumerate(image_urls(recs.get(pid, {}))):
                if total >= MAX_BYTES:
                    print(f"STOP: reached {total / 1e9:.2f} GB cap; remaining images not downloaded")
                    print(f"saved {n_ok}, failed {n_fail}, skipped {n_skip}")
                    return 0
                out = IMG_DIR / f"{pid}_{k}.{ext_of(url)}"
                if out.exists():
                    n_skip += 1
                    continue
                if (pid, str(k)) in tried:
                    n_skip += 1
                    continue
                status, body = 0, b""
                for attempt in range(2):  # one retry
                    try:
                        status, body = fetch(url)
                        break
                    except urllib.error.HTTPError as e:
                        status = e.code
                        # 4xx other than 429 is final (404 = deleted on Reddit,
                        # ~25% of URLs in a 2026-12-05 sample): don't retry.
                        if 400 <= e.code < 500 and e.code != 429:
                            break
                    except (urllib.error.URLError, TimeoutError, ConnectionError):
                        status = -1
                    time.sleep(SLEEP_S)
                if status == 200 and body:
                    out.write_bytes(body)
                    total += len(body)
                    n_ok += 1
                else:
                    n_fail += 1
                w.writerow([pid, k, url, status, len(body), created.isoformat()])
                mf.flush()
                time.sleep(SLEEP_S)

    print(f"saved {n_ok}, failed {n_fail}, skipped {n_skip}; total {total / 1e6:,.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
