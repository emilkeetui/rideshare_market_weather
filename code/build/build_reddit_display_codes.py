# ============================================================
# Script: build_reddit_display_codes.py
# Purpose: Merge the hand-coded (Claude subagent) JSON Lines on what drivers
#          saw in the Uber/Lyft apps into one long table, validate every row
#          against the codebook enums, and attach post dates.
# Inputs: <codes_dir>/codes_NNN.jsonl      (text coding, main coder)
#         <codes_dir>/recode_NNN.jsonl     (text coding, blind 10% recode)
#         <codes_dir>/img_codes_NNN.jsonl  (NYC screenshot coding)
#         clean_data/reddit_display_candidates.parquet
#         docs/reddit_display_codebook.md (enums, kept in sync by hand)
# Outputs: clean_data/reddit_display_codes.parquet
#          (one row per post x feature x source x coder; relevant=False rows
#          keep the post in the table with feature/status null)
# Notes:  created_local is America/New_York (from the candidates parquet);
#         no timestamps are converted here.
#         Plan: .claude/plans/reddit-app-display-claims-test.md
# Author: EK  Date: 2026-12-06
# ============================================================

import json
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CAND = PROJECT_ROOT / "clean_data" / "reddit_display_candidates.parquet"
OUT_PARQUET = PROJECT_ROOT / "clean_data" / "reddit_display_codes.parquet"

ENUMS = {
    "platform": {"uber", "lyft", "both", "unknown"},
    "geo": {"nyc5", "nyc_suburb", "nj", "other_us", "non_us", "unknown"},
    "feature": {"pickup_eta", "rider_rating", "rider_name", "destination", "trip_length_time",
                "direction", "upfront_total_pay", "rate_card", "surge_multiplier",
                "surge_plus_dollar", "surge_on_request", "rider_fare_before", "rider_fare_after",
                "bonus_quest_streak", "acceptance_gate", "trip_radar"},
    "status": {"shown", "not_shown", "became_shown", "became_hidden", "shown_if_gated",
               "mentioned_unclear"},
    "screen": {"request_card", "map", "trip_in_progress", "receipt_earnings", "settings",
               "unknown"},
    "confidence": {"high", "med", "low"},
}
FILE_KINDS = {"codes_": ("text", "main"), "recode_": ("text", "recode"),
              "img_codes_": ("image", "main")}
KEEP = ["post_id", "relevant", "platform", "geo", "geo_basis", "feature", "status", "screen",
        "quote", "confidence", "date_ref", "image_file", "is_app_screen", "nyc_cues",
        "dollar_text", "trip_type"]


def read_codes(codes_dir: Path) -> tuple[pd.DataFrame, int]:
    rows, n_bad_json = [], 0
    for prefix, (source, coder) in FILE_KINDS.items():
        for p in sorted(codes_dir.glob(f"{prefix}*.jsonl")):
            for line in p.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    n_bad_json += 1
                    continue
                rec = {k: rec.get(k) for k in KEEP}
                rec.update(source=source, coder=coder, batch_file=p.name)
                rows.append(rec)
    return pd.DataFrame(rows), n_bad_json


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: build_reddit_display_codes.py <codes_dir>")
        return 1
    df, n_bad_json = read_codes(Path(sys.argv[1]))
    print(f"Read {len(df):,} code lines; {n_bad_json} lines were not valid JSON")
    print(df.groupby(["source", "coder"]).size())

    df["post_id"] = df["post_id"].astype(str)
    df["relevant"] = df["relevant"].fillna(False).astype(bool)
    # A relevant row must carry valid enums; an irrelevant row keeps only its id.
    rel = df["relevant"]
    bad = pd.Series(False, index=df.index)
    for col, allowed in ENUMS.items():
        bad_col = rel & ~df[col].isin(allowed)
        if bad_col.any():
            print(f"  invalid {col}: {bad_col.sum()} rows, e.g. "
                  f"{df.loc[bad_col, col].value_counts().head(5).to_dict()}")
        bad |= bad_col
    print(f"Relevant rows: {rel.sum():,}; dropped for invalid enums: {bad.sum():,}")
    df = df[~bad].copy()

    cand = pd.read_parquet(CAND, engine="pyarrow")
    unknown = ~df["post_id"].isin(cand["post_id"])
    print(f"Code rows whose post_id is not a candidate (dropped): {unknown.sum()}")
    df = df[~unknown].merge(cand, on="post_id", how="left", validate="many_to_one")

    for col in ["main", "recode"]:
        coded = df.loc[(df["source"] == "text") & (df["coder"] == col), "post_id"].nunique()
        print(f"Text posts coded ({col}): {coded:,} of {len(cand):,} candidates")
    missing = set(cand["post_id"]) - set(df.loc[(df["source"] == "text") & (df["coder"] == "main"),
                                                "post_id"])
    print(f"Candidates with no main text code: {len(missing)}"
          + (f", e.g. {sorted(missing)[:10]}" if missing else ""))

    assert str(df["created_local"].dt.tz) == "America/New_York", "created_local tz is wrong"
    for c in ["is_app_screen"]:
        df[c] = df[c].astype("boolean")
    for c in KEEP + ["source", "coder", "batch_file"]:
        if c not in ("relevant", "is_app_screen"):
            df[c] = df[c].astype("string")
    print(df.dtypes)
    print(df[df["relevant"]].groupby([df["created_local"].dt.year, "geo"]).size()
          .unstack(fill_value=0))

    if OUT_PARQUET.exists():
        print(f"WARNING: {OUT_PARQUET} already exists -- overwriting")
    df.to_parquet(OUT_PARQUET, index=False, engine="pyarrow")
    chk = pd.read_parquet(OUT_PARQUET, engine="pyarrow")
    print(f"Wrote {len(chk):,} rows x {chk.shape[1]} cols to {OUT_PARQUET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
