
from pathlib import Path
import json
import polars as pl

# ============================================================
# GRIDIRONHEALTH: OFFICIAL RESEARCH SCOPE
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent
PROCESSED = PROJECT_ROOT / "data" / "processed"
RAW = PROJECT_ROOT / "data" / "raw"

START_SEASON = 2013
END_SEASON = 2025

RESEARCH_NAMES = [
    "brent grimes",
    "david nelson",
    "jason kelce",
    "darrelle revis",
    "todd herremans",
    "von miller",
    "travis benjamin",
]

PROCESSED.mkdir(parents=True, exist_ok=True)

print("=" * 75)
print("GRIDIRONHEALTH: APPLYING OFFICIAL RESEARCH SCOPE")
print(f"Seasons: {START_SEASON}-{END_SEASON}")
print("=" * 75)


def read_csv(path):
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")
    return pl.read_csv(path, infer_schema_length=10000)


def check_season_column(df, filename):
    if "season" not in df.columns:
        raise ValueError(f"{filename} does not contain a season column.")


# ============================================================
# 1. LOAD EXISTING RESEARCH DATA
# ============================================================

ledger_path = PROCESSED / "injury_candidate_ledger.csv"
coverage_path = PROCESSED / "candidate_workload_coverage.csv"
snap_path = PROCESSED / "player_game_snap_history.csv"
schedule_path = RAW / "schedules.parquet"

ledger = read_csv(ledger_path)
coverage = read_csv(coverage_path)
snap_history = read_csv(snap_path)

if not schedule_path.exists():
    raise FileNotFoundError(f"Required file not found: {schedule_path}")

schedule = pl.read_parquet(schedule_path)

# Validate the correct season field in each dataset.
season_columns = [
    (ledger, "season", "injury_candidate_ledger.csv"),
    (coverage, "normalized_season", "candidate_workload_coverage.csv"),
    (snap_history, "season", "player_game_snap_history.csv"),
    (schedule, "season", "schedules.parquet"),
]

for df, column, filename in season_columns:
    if column not in df.columns:
        raise ValueError(
            f"{filename} does not contain expected column '{column}'."
        )

print("\nAll source datasets passed season-column validation.")


# ============================================================
# 2. FILTER ALL RESEARCH DATA TO 2013-2025
# ============================================================

scoped_ledger = ledger.filter(
    pl.col("season").is_between(START_SEASON, END_SEASON)
)

scoped_coverage = coverage.filter(
    pl.col("normalized_season").is_between(
        START_SEASON, END_SEASON
    )
)

scoped_snaps = snap_history.filter(
    pl.col("season").is_between(START_SEASON, END_SEASON)
)

scoped_schedule = schedule.filter(
    pl.col("season").is_between(START_SEASON, END_SEASON)
)


# ============================================================
# 3. SAVE SCOPED RESEARCH FILES
# Original source files remain unchanged.
# ============================================================

outputs = {
    "injury_candidate_ledger_2013_2025.csv": scoped_ledger,
    "candidate_workload_coverage_2013_2025.csv": scoped_coverage,
    "player_game_snap_history_2013_2025.csv": scoped_snaps,
    "schedule_2013_2025.csv": scoped_schedule,
}

for filename, df in outputs.items():
    destination = PROCESSED / filename
    df.write_csv(destination)
    print(f"Saved: {destination.relative_to(PROJECT_ROOT)}")
    print(f"Rows: {df.height:,}")


# ============================================================
# 4. MATCH EXTERNALLY RESEARCHED PLAYERS
# ============================================================

matches = (
    scoped_ledger
    .with_columns(
        pl.col("full_name")
        .str.to_lowercase()
        .str.strip_chars()
        .alias("_name")
    )
    .filter(pl.col("_name").is_in(RESEARCH_NAMES))
    .select([
        "candidate_row_id",
        "season",
        "team",
        "week",
        "gsis_id",
        "full_name",
        "report_primary_injury",
        "report_secondary_injury",
        "practice_primary_injury",
        "practice_secondary_injury",
        "report_status",
        "practice_status",
        "date_modified",
        "candidate_diagnosis_text",
        "verification_status",
        "season_ending_verified",
    ])
    .sort(["season", "full_name", "week"])
)

matches_path = PROCESSED / "research_candidate_matches.csv"
matches.write_csv(matches_path)

print("\n" + "=" * 75)
print("EXTERNALLY RESEARCHED PLAYER MATCHES")
print("=" * 75)
print(f"Matched candidate report rows: {matches.height}")
print(matches)

print(f"\nSaved: {matches_path.relative_to(PROJECT_ROOT)}")


# ============================================================
# 5. REPORT WHICH RESEARCHED PLAYERS ARE IN SCOPE
# ============================================================

player_results = []

for name in RESEARCH_NAMES:
    player_rows = matches.filter(
        pl.col("full_name").str.to_lowercase().str.strip_chars()
        == name
    )

    player_results.append({
        "player_name": name.title(),
        "candidate_report_rows": player_rows.height,
        "seasons_found": (
            ", ".join(
                str(x)
                for x in sorted(
                    player_rows["season"].unique().to_list()
                )
            )
            if player_rows.height else "None"
        ),
        "research_status": (
            "candidate_found_needs_event_verification"
            if player_rows.height
            else "no_candidate_match_found"
        ),
    })

player_report = pl.DataFrame(player_results)

player_report_path = PROCESSED / "research_player_match_summary.csv"
player_report.write_csv(player_report_path)

print("\n" + "=" * 75)
print("RESEARCHED PLAYER MATCH SUMMARY")
print("=" * 75)
print(player_report)


# ============================================================
# 6. CREATE OFFICIAL SCOPE CONFIGURATION
# ============================================================

scope_config = {
    "project": "GridironHealth",
    "league": "NFL",
    "start_season": START_SEASON,
    "end_season": END_SEASON,
    "number_of_seasons": END_SEASON - START_SEASON + 1,
    "injury_population": (
        "Independently verified season-ending lower-body "
        "soft-tissue injuries"
    ),
    "workload_measures": [
        "offensive_snaps",
        "defensive_snaps",
        "special_teams_snaps",
    ],
    "return_definition": (
        "First subsequent NFL game with at least one recorded snap"
    ),
    "excluded_seasons": {
        "2012": "Individual-player snap-count data unavailable"
    },
    "game_type_policy": (
        "Preserve regular-season and postseason game types separately"
    ),
}

config_path = PROCESSED / "research_scope_config.json"

with open(config_path, "w", encoding="utf-8") as file:
    json.dump(scope_config, file, indent=4)

print(f"\nSaved: {config_path.relative_to(PROJECT_ROOT)}")


# ============================================================
# 7. GENERATE SCOPE AND DATA COVERAGE AUDIT
# ============================================================

snap_seasons = sorted(scoped_snaps["season"].unique().to_list())
schedule_seasons = sorted(scoped_schedule["season"].unique().to_list())
ledger_seasons = sorted(scoped_ledger["season"].unique().to_list())

audit_lines = [
    "GRIDIRONHEALTH RESEARCH SCOPE AUDIT",
    "=" * 60,
    f"Official research seasons: {START_SEASON}-{END_SEASON}",
    f"Number of seasons: {END_SEASON - START_SEASON + 1}",
    "",
    f"Candidate ledger rows: {scoped_ledger.height:,}",
    f"Workload coverage records: {scoped_coverage.height:,}",
    f"Player-game snap records: {scoped_snaps.height:,}",
    f"Schedule records: {scoped_schedule.height:,}",
    "",
    f"Candidate ledger seasons: {ledger_seasons}",
    f"Snap history seasons: {snap_seasons}",
    f"Schedule seasons: {schedule_seasons}",
    "",
    "Game-type distribution in snap history:",
]

game_types = (
    scoped_snaps
    .group_by("game_type")
    .agg(pl.len().alias("records"))
    .sort("game_type")
)

for row in game_types.iter_rows(named=True):
    audit_lines.append(
        f"  {row['game_type']}: {row['records']:,} player-game records"
    )

audit_lines.extend([
    "",
    "IMPORTANT METHODOLOGICAL LIMITATIONS:",
    "- Candidate reports are not verified injury events.",
    "- Season-ending status requires independent evidence.",
    "- Injury report update dates are not automatically injury dates.",
    "- Workload must be calculated using games before the injury event.",
    "- Missing snap data must never be interpreted as zero snaps.",
    "- Return requires the first subsequent game with recorded snaps.",
    "- Regular-season and postseason game types remain distinguishable.",
    "",
    "2012 is excluded because individual-player snap-count data",
    "is unavailable in the current source collection.",
])

audit_path = PROCESSED / "research_scope_audit.txt"
audit_path.write_text("\n".join(audit_lines), encoding="utf-8")

print(f"\nSaved: {audit_path.relative_to(PROJECT_ROOT)}")


# ============================================================
# 8. FINAL SUMMARY
# ============================================================

print("\n" + "=" * 75)
print("SCOPE UPDATE COMPLETE")
print("=" * 75)

print(f"Official seasons: {START_SEASON}-{END_SEASON}")
print(f"Candidate rows retained: {scoped_ledger.height:,}")
print(f"Snap records retained: {scoped_snaps.height:,}")
print(f"Schedule records retained: {scoped_schedule.height:,}")
print(f"Research candidate matches: {matches.height:,}")

print("\nOriginal raw and processed source files were not overwritten.")
print("New scoped files are saved in data/processed/.")
print("\nNext milestone: independently verify injury events.")


