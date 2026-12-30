
from pathlib import Path
import polars as pl

RAW = Path("data/raw")
OUT = Path("data/processed")
OUT.mkdir(parents=True, exist_ok=True)

print("=" * 70)
print("GRIDIRONHEALTH: CONSOLIDATED RESEARCH PIPELINE")
print("=" * 70)

# ------------------------------------------------------------
# 1. LOAD ALL CORE DATA
# ------------------------------------------------------------

injuries = pl.read_parquet(RAW / "injuries.parquet")
snaps = pl.read_parquet(RAW / "snap_counts.parquet")
schedules = pl.read_parquet(RAW / "schedules.parquet")
players = pl.read_parquet(RAW / "players.parquet")

candidates = pl.read_csv(
    OUT / "injury_keyword_candidates.csv",
    infer_schema_length=10000
)

print("\n[1/6] All source datasets loaded.")

# ------------------------------------------------------------
# 2. IDENTIFY PLAYER ID CROSSWALK
# ------------------------------------------------------------

gsis_col = "gsis_id" if "gsis_id" in players.columns else None

pfr_col = next(
    (c for c in ["pfr_id", "pfr_player_id"] if c in players.columns),
    None
)

if not gsis_col or not pfr_col:
    raise ValueError(
        "Could not identify GSIS/PFR identifiers in player registry. "
        f"Available columns: {players.columns}"
    )

crosswalk_raw = (
    players
    .select([
        pl.col(gsis_col).alias("gsis_id"),
        pl.col(pfr_col).alias("pfr_player_id")
    ])
    .drop_nulls()
    .unique()
)

# Retain only PFR IDs mapping to exactly one GSIS ID.
crosswalk = (
    crosswalk_raw
    .group_by("pfr_player_id")
    .agg(
        pl.col("gsis_id").n_unique().alias("gsis_matches"),
        pl.col("gsis_id").first().alias("gsis_id")
    )
    .filter(pl.col("gsis_matches") == 1)
    .select(["pfr_player_id", "gsis_id"])
)

crosswalk.write_csv(OUT / "player_id_crosswalk.csv")

print("\n[2/6] PLAYER ID CROSSWALK")
print(f"Registry mappings: {crosswalk.height}")
print(
    "Ambiguous PFR IDs excluded: "
    f"{crosswalk_raw.height - crosswalk.height}"
)

# ------------------------------------------------------------
# 3. BUILD PLAYER-SEASON WORKLOAD DATA
# ------------------------------------------------------------

snap_columns = [
    "pfr_player_id",
    "season",
    "offense_snaps",
    "defense_snaps",
    "st_snaps"
]

missing = [c for c in snap_columns if c not in snaps.columns]

if missing:
    raise ValueError(f"Missing snap columns: {missing}")

matched_snaps = snaps.join(
    crosswalk,
    on="pfr_player_id",
    how="left"
)

matched_snaps = matched_snaps.with_columns([
    pl.col(c).fill_null(0)
    for c in ["offense_snaps", "defense_snaps", "st_snaps"]
])

workload = (
    matched_snaps
    .filter(pl.col("gsis_id").is_not_null())
    .group_by(["gsis_id", "season"])
    .agg([
        pl.col("offense_snaps").sum().alias("offensive_snaps"),
        pl.col("defense_snaps").sum().alias("defensive_snaps"),
        pl.col("st_snaps").sum().alias("special_teams_snaps"),
        pl.len().alias("snap_game_rows")
    ])
    .with_columns(
        (
            pl.col("offensive_snaps")
            + pl.col("defensive_snaps")
            + pl.col("special_teams_snaps")
        ).alias("total_snaps")
    )
    .sort(["season", "gsis_id"])
)

workload.write_csv(OUT / "player_season_workload.csv")

print("\n[3/6] PLAYER-SEASON WORKLOAD")
print(f"Matched player-season records: {workload.height}")
print(
    "Unmatched snap rows: "
    f"{matched_snaps.filter(pl.col('gsis_id').is_null()).height}"
)

# ------------------------------------------------------------
# 4. CONSOLIDATE CANDIDATES BY PLAYER-SEASON
# ------------------------------------------------------------

if "full_name" not in candidates.columns:
    candidates = candidates.with_columns(
        pl.col("gsis_id").alias("full_name")
    )

candidates = candidates.with_columns(
    pl.col("season").cast(pl.Int64, strict=False)
)

candidate_season = (
    candidates
    .filter(
        pl.col("gsis_id").is_not_null()
        & pl.col("season").is_not_null()
    )
    .group_by(["gsis_id", "season"])
    .agg([
        pl.len().alias("candidate_report_rows"),
        pl.col("full_name")
        .drop_nulls()
        .unique()
        .sort()
        .str.join(" | ")
        .alias("player_names")
    ])
    .sort(["season", "gsis_id"])
)

candidate_season.write_csv(
    OUT / "candidate_player_season_review.csv"
)

print("\n[4/6] CANDIDATE REVIEW GROUPS")
print(f"Player-season candidate groups: {candidate_season.height}")

# ------------------------------------------------------------
# 5. ATTACH WORKLOAD CONTEXT
# ------------------------------------------------------------

candidate_context = candidate_season.join(
    workload,
    on=["gsis_id", "season"],
    how="left"
)

candidate_context.write_csv(
    OUT / "candidate_workload_context.csv"
)

with_workload = candidate_context.filter(
    pl.col("total_snaps").is_not_null()
).height

without_workload = candidate_context.filter(
    pl.col("total_snaps").is_null()
).height

print("\n[5/6] CANDIDATE WORKLOAD CONTEXT")
print(f"Candidate groups with workload records: {with_workload}")
print(f"Candidate groups without workload records: {without_workload}")

# ------------------------------------------------------------
# 6. COVERAGE AND QUALITY REPORT
# ------------------------------------------------------------

injury_seasons = injuries.select(
    pl.col("season").n_unique()
).item()

snap_seasons = snaps.select(
    pl.col("season").n_unique()
).item()

schedule_seasons = schedules.select(
    pl.col("season").n_unique()
).item()

quality = {
    "injury_report_rows": injuries.height,
    "keyword_candidate_rows": candidates.height,
    "candidate_player_season_groups": candidate_season.height,
    "player_registry_rows": players.height,
    "crosswalk_mappings": crosswalk.height,
    "snap_count_rows": snaps.height,
    "matched_snap_rows": matched_snaps.filter(
        pl.col("gsis_id").is_not_null()
    ).height,
    "unmatched_snap_rows": matched_snaps.filter(
        pl.col("gsis_id").is_null()
    ).height,
    "player_season_workload_records": workload.height,
    "candidate_groups_with_workload": with_workload,
    "candidate_groups_without_workload": without_workload,
    "injury_report_seasons": injury_seasons,
    "snap_count_seasons": snap_seasons,
    "schedule_seasons": schedule_seasons,
}

with open(
    OUT / "pipeline_quality_report.txt",
    "w",
    encoding="utf-8"
) as f:
    for key, value in quality.items():
        f.write(f"{key}: {value}\n")

print("\n[6/6] PIPELINE QUALITY REPORT")

for key, value in quality.items():
    print(f"{key}: {value}")

print("\n" + "=" * 70)
print("PIPELINE COMPLETE")
print("=" * 70)

print("\nGenerated files:")

for filename in [
    "player_id_crosswalk.csv",
    "player_season_workload.csv",
    "candidate_player_season_review.csv",
    "candidate_workload_context.csv",
    "pipeline_quality_report.txt"
]:
    print(f"  data/processed/{filename}")

print("\nIMPORTANT:")
print("Season-level workload is not pre-injury workload.")
print("Candidate reports are not verified injury events.")
print("No season-ending status has been inferred.")


