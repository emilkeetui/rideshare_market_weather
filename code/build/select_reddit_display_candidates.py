# ============================================================
# Script: select_reddit_display_candidates.py
# Purpose: Pick the Reddit posts to hand-code for what drivers saw in the
#          Uber/Lyft apps (request card, rate card, surge, receipt), and split
#          them into coding batches. Candidates = every nyc_flag post, plus
#          non-NYC posts that match a narrow display regex (the non-NYC posts
#          are the benchmark for the national upfront-pay rollouts of 2022).
# Inputs: clean_data/reddit_nyc_driver_posts.parquet
#         raw_data/reddit/images/ (read only: file names listed, images not opened)
# Outputs: clean_data/reddit_display_candidates.parquet
#          <batch_dir>/batch_NNN.txt (coding text, outside the project; the
#          directory is the first command-line argument)
# Notes:  created_local is already America/New_York (set in
#         build_reddit_pay_evidence.py); not converted again here.
#         Plan: .claude/plans/reddit-app-display-claims-test.md
# Author: EK  Date: 2026-12-05
# ============================================================

import re
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
IN_PARQUET = PROJECT_ROOT / "clean_data" / "reddit_nyc_driver_posts.parquet"
IMG_DIR = PROJECT_ROOT / "raw_data" / "reddit" / "images"
OUT_PARQUET = PROJECT_ROOT / "clean_data" / "reddit_display_candidates.parquet"

BATCH_SIZE = 150
MAX_CHARS = 3000
DISPLAY_RE = (r"up\s?front|see (?:the )?destination|trip radar|rate card|per[- ]mile|per[- ]minute"
              r"|rider(?:'s)? rating|pax rating|\+\s?\$\d|before (?:i |you )?accept|rider paid"
              r"|take rate")


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: select_reddit_display_candidates.py <batch_dir>")
        return 1
    batch_dir = Path(sys.argv[1])
    if OUT_PARQUET.exists():
        print(f"STOP: {OUT_PARQUET} already exists; not overwriting")
        return 1
    batch_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(IN_PARQUET, engine="pyarrow",
                         columns=["post_id", "subreddit", "created_local", "title", "text",
                                  "permalink", "n_images", "nyc_flag"])
    print(f"Read {len(df):,} posts")
    blob = df["title"] + " " + df["text"]
    display = blob.str.contains(DISPLAY_RE, case=False, regex=True)
    df["select_reason"] = None
    df.loc[display, "select_reason"] = "display_regex"
    df.loc[df["nyc_flag"] & display, "select_reason"] = "nyc_and_display"
    df.loc[df["nyc_flag"] & ~display, "select_reason"] = "nyc"
    cand = df[df["select_reason"].notna()].copy()
    print(cand["select_reason"].value_counts())

    # Saved image files per post, as named on disk ({post_id}_{k}.{ext}), in
    # gallery order k. Only HTTP-200 downloads exist as files.
    on_disk = pd.DataFrame({"f": [p.name for p in IMG_DIR.iterdir() if p.name != "manifest.csv"]})
    on_disk["post_id"] = on_disk["f"].str.rsplit("_", n=1).str[0]
    on_disk["k"] = on_disk["f"].str.rsplit("_", n=1).str[1].str.split(".").str[0].astype(int)
    files = on_disk.sort_values(["post_id", "k"]).groupby("post_id")["f"].apply(list)
    cand["image_files"] = cand["post_id"].map(files)

    cand = cand.sort_values(["subreddit", "created_local"]).reset_index(drop=True)
    cand["batch_id"] = (cand.index // BATCH_SIZE).astype("int32")
    print(f"Candidates: {len(cand):,} posts in {cand['batch_id'].nunique()} batches")
    assert cand["post_id"].is_unique, "duplicate post_id among candidates"

    for b, g in cand.groupby("batch_id"):
        out = []
        for r in g.itertuples():
            text = re.sub(r"\s+", " ", r.text or "").strip()
            if len(text) > MAX_CHARS:
                text = text[:MAX_CHARS] + " [...]"
            imgs = ", ".join(r.image_files) if isinstance(r.image_files, list) else "none saved"
            out.append(f"=== POST {r.post_id} | {r.created_local:%Y-%m-%d} | r/{r.subreddit}"
                       f" | images: {r.n_images} ({imgs})\nTITLE: {r.title}\nTEXT: {text}\n")
        (batch_dir / f"batch_{b:03d}.txt").write_text("\n".join(out), encoding="utf-8")

    keep = ["post_id", "created_local", "subreddit", "permalink", "select_reason", "batch_id"]
    cand = cand[keep]
    assert str(cand["created_local"].dt.tz) == "America/New_York", "created_local tz is wrong"
    print(cand.dtypes)
    cand.to_parquet(OUT_PARQUET, index=False, engine="pyarrow")
    chk = pd.read_parquet(OUT_PARQUET, engine="pyarrow")
    print(f"Wrote {len(chk):,} rows to {OUT_PARQUET}; "
          f"{chk['created_local'].min()} to {chk['created_local'].max()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
