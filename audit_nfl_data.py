
import polars as pl
from pathlib import Path

RAW = Path("data/raw")
PROCESSED = Path("data/processed")

injuries = pl.read_parquet(RAW / "injuries.parquet")
snaps = pl.read_parquet(RAW / "snap_counts.parquet")
schedules = pl.read_parquet(RAW / "schedules.parquet")
candidates = pl.read_csv(
    PROCESSED / "injury_keyword_candidates.csv",
    infer_schema_length=10000
)

print("\n" + "=" * 65)
print("GRIDIRONHEALTH: DATA COVERAGE AUDIT")
print("=" * 65)

# 1. Injury-report coverage by season
print("\n1. INJURY REPORT COVERAGE")

injury_summary = (
    injuries
    .group_by("season")
    .agg(
        pl.len().alias("report_rows"),
        pl.col("gsis_id").n_unique().alias("unique_players"),
        pl.col("week").n_unique().alias("weeks_covered"),
        pl.col("report_primary_injury").count().alias("primary_diagnoses"),
        pl.col("report_secondary_injury").count().alias("secondary_diagnoses"),
        (pl.col("report_status") == "Out").sum().alias("reported_out_rows")
    )
    .sort("season")
)

print(injury_summary)

# 2. Candidate coverage by season
print("\n2. KEYWORD CANDIDATE COVERAGE")

candidate_summary = (
    candidates
    .group_by("season")
    .agg(
        pl.len().alias("candidate_rows"),
        pl.col("gsis_id").n_unique().alias("unique_players")
    )
    .sort("season")
)

print(candidate_summary)

# 3. Schedule coverage by season
print("\n3. SCHEDULE COVERAGE")

schedule_summary = (
    schedules
    .group_by("season")
    .agg(
        pl.len().alias("scheduled_games"),
        pl.col("game_id").n_unique().alias("unique_games")
    )
    .sort("season")
)

print(schedule_summary)

# 4. Snap-count coverage
print("\n4. SNAP COUNT DATA")

print("Snap-count columns:")
print(snaps.columns)

snap_summary = (
    snaps
    .group_by("season")
    .agg(
        pl.len().alias("snap_rows"),
        pl.col("week").n_unique().alias("weeks_covered")
    )
    .sort("season")
)

print(snap_summary)

# 5. Confirm the verified master dataset is still empty
print("\n5. VERIFIED INJURY MASTER")

master_path = PROCESSED / "verified_injury_master.csv"

if master_path.exists():
    master = pl.read_csv(master_path)
    print(f"Verified records currently present: {master.height}")
else:
    print("Verified master file not found.")

print("\n" + "=" * 65)
print("AUDIT COMPLETE")
print("=" * 65)
