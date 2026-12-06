# ============================================================
# Script: build_reddit_pay_evidence.py
# Purpose: Flatten the Arctic Shift Reddit JSONL (r/uberdrivers, r/lyftdrivers)
#          into one row per post, with regex flags for NYC and for
#          driver-app pay terms (surge, upfront, rate card...). Posts only:
#          comments are out of scope (EK, 2026-12-04), so `kind` is always
#          "post" and the leftover comments/ folder is not read.
# Inputs: raw_data/reddit/arctic_shift/posts_nyc_or_image/*.jsonl
#         (posts that mention NYC or carry an image; see the downloader)
# Outputs: clean_data/reddit_nyc_driver_posts.parquet
#          output/sum/reddit_pay_terms_by_month.csv
# Notes:  Timestamps: `created_utc` is epoch seconds UTC; converted once here
#         to America/New_York (`created_local`) and stored only as local time.
#         Flags are case-insensitive regexes over title + text.
# Author: EK  Date: 2026-12-04
# ============================================================

import json
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "raw_data" / "reddit" / "arctic_shift"
OUT_PARQUET = PROJECT_ROOT / "clean_data" / "reddit_nyc_driver_posts.parquet"
OUT_CSV = PROJECT_ROOT / "output" / "sum" / "reddit_pay_terms_by_month.csv"

FLAG_PATTERNS = {
    "nyc_flag": r"\bNYC\b|new york|\bTLC\b|queens|brooklyn|bronx|manhattan|staten island"
                r"|\bJFK\b|laguardia|\bLGA\b|\bnew york city\b",
    "uber_flag": r"\buber\b",
    "lyft_flag": r"\blyft\b",
    "surge": r"surge",
    r"multiplier": r"\b\d(\.\d{1,2})?\s?x\b",
    "plus_dollar": r"\+\s?\$\d",
    "upfront": r"up\s?front",
    "rate_card": r"per[- ]mile|per[- ]minute|rate card|/mi\b|/min\b",
    "receipt": r"receipt|trip details|fare breakdown",
    "rider_paid": r"rider paid|customer (?:price|paid)|passenger paid|what the rider",
    "service_fee": r"service fee|take rate|booking fee|uber(?:'s)? cut|lyft(?:'s)? cut",
    "prime_time": r"prime ?time",
    "power_zone": r"power zone|ppz",
    "bonus_zone": r"bonus zone",
    "streak": r"streak",
    "lockout": r"lock ?out|unable to go online|can't go online",
    "min_pay": r"minimum pay|min pay|tlc (?:rate|pay|minimum)",
}
PAY_FLAGS = [k for k in FLAG_PATTERNS if k not in ("nyc_flag", "uber_flag", "lyft_flag")]


def read_jsonl(folder: str) -> list[dict]:
    rows = []
    for p in sorted((RAW_DIR / folder).glob("*.jsonl")):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
    return rows


def count_images(rec: dict) -> int:
    """Image count for a post: gallery metadata, else 1 for a direct image URL.
    Preview thumbnails of link posts are not counted (same rule as has_image()
    in download_reddit_driver_posts.py)."""
    meta = rec.get("media_metadata")
    if isinstance(meta, dict) and meta:
        return len(meta)
    url = (rec.get("url") or "").lower().split("?")[0]
    if "i.redd.it" in url or "i.imgur.com" in url or url.endswith((".jpg", ".jpeg", ".png", ".gif")):
        return 1
    return 0


def main() -> int:
    posts = read_jsonl("posts_nyc_or_image")
    print(f"Read {len(posts):,} post records")

    rows = []
    for r in posts:
        rows.append({"item_id": "t3_" + str(r["id"]), "kind": "post", "post_id": str(r["id"]),
                     "subreddit": r.get("subreddit"), "created_utc": r.get("created_utc"),
                     "title": r.get("title") or "", "text": r.get("selftext") or "",
                     "permalink": r.get("permalink"), "score": r.get("score"),
                     "n_images": count_images(r)})
    df = pd.DataFrame(rows).drop_duplicates("item_id")
    df["created_utc"] = pd.to_numeric(df["created_utc"])

    # Timezone: epoch seconds are UTC; convert once to America/New_York.
    df["created_local"] = (pd.to_datetime(df["created_utc"], unit="s", utc=True)
                           .dt.tz_convert("America/New_York"))
    assert str(df["created_local"].dt.tz) == "America/New_York", "created_local tz is wrong"
    df = df.drop(columns="created_utc")

    blob = df["title"] + " " + df["text"]
    for name, pat in FLAG_PATTERNS.items():
        df[name] = blob.str.contains(pat, case=False, regex=True)
    df["pay_flag"] = df[PAY_FLAGS].any(axis=1)

    df["score"] = pd.to_numeric(df["score"], errors="coerce").astype("Int64")
    df["n_images"] = df["n_images"].astype("int32")

    print(df.dtypes)
    print(f"Rows: {len(df):,}")
    print(f"Date range: {df['created_local'].min()} to {df['created_local'].max()}")
    print(df.groupby(["subreddit", "kind"]).size())

    OUT_PARQUET.parent.mkdir(exist_ok=True)
    if OUT_PARQUET.exists():
        print(f"WARNING: {OUT_PARQUET} already exists -- overwriting")
    df.to_parquet(OUT_PARQUET, index=False, engine="pyarrow")

    # Monthly flag counts among NYC rows, by platform (uber / lyft / both).
    nyc = df[df["nyc_flag"]].copy()
    nyc["month"] = nyc["created_local"].dt.strftime("%Y-%m")
    # Platform from the words "uber"/"lyft"; a post naming neither (42% of NYC
    # posts) takes its subreddit's platform rather than being dropped.
    nyc["platform"] = nyc["subreddit"].str.lower().map({"uberdrivers": "uber",
                                                        "lyftdrivers": "lyft"})
    nyc.loc[nyc["uber_flag"] & ~nyc["lyft_flag"], "platform"] = "uber"
    nyc.loc[nyc["lyft_flag"] & ~nyc["uber_flag"], "platform"] = "lyft"
    nyc.loc[nyc["uber_flag"] & nyc["lyft_flag"], "platform"] = "both"
    assert nyc["platform"].notna().all(), "NYC post from an unexpected subreddit"
    cols = ["pay_flag"] + PAY_FLAGS
    summ = nyc.groupby(["month", "platform"])[cols].sum().astype(int)
    summ.insert(0, "n_rows", nyc.groupby(["month", "platform"]).size())
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    summ.reset_index().to_csv(OUT_CSV, index=False)
    print(f"Wrote {OUT_PARQUET} and {OUT_CSV}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
