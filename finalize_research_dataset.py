
"""
GRIDIRONHEALTH
Final Research Dataset Preparation
NFL seasons: 2012-2025

Purpose:
1. Build player-game snap history.
2. Preserve individual injury-report candidate rows.
3. Classify explicit lower-body injury terminology.
4. Audit player ID mappings.
5. Measure candidate workload coverage.
6. Generate event-level verification templates.
7. Produce a consolidated data-quality report.

IMPORTANT:
This script does NOT independently verify season-ending injuries.
Only independently researched, evidence-supported cases belong
in the verified injury registry.
"""

from pathlib import Path
import re
import pandas as pd
import numpy as np


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parent

RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

PROCESSED.mkdir(parents=True, exist_ok=True)

SEASONS = list(range(2012, 2026))

FILES = {
    "injuries": RAW / "injuries.parquet",
    "snaps": RAW / "snap_counts.parquet",
    "schedules": RAW / "schedules.parquet",
    "players": RAW / "players.parquet",
    "crosswalk": PROCESSED / "player_id_crosswalk.csv",
    "candidates": PROCESSED / "injury_keyword_candidates.csv",
}

OUTPUTS = {
    "game_history": PROCESSED / "player_game_snap_history.csv",
    "candidate_ledger": PROCESSED / "injury_candidate_ledger.csv",
    "diagnosis_summary": PROCESSED / "injury_diagnosis_summary.csv",
    "crosswalk_audit": PROCESSED / "player_id_crosswalk_audit.csv",
    "unmatched_snaps": PROCESSED / "unmatched_snap_records.csv",
    "coverage": PROCESSED / "candidate_workload_coverage.csv",
    "verification_template": PROCESSED / "injury_event_verification_template.csv",
    "quality_report": PROCESSED / "final_data_quality_report.txt",
}


# ============================================================
# 2. HELPER FUNCTIONS
# ============================================================

def require_file(path):
    if not path.exists():
        raise FileNotFoundError(
            f"Required file not found: {path}\n"
            "Run the earlier data collection and pipeline scripts first."
        )


def find_column(df, possible_names):
    """Find a column using case-insensitive aliases."""
    lookup = {str(c).lower(): c for c in df.columns}

    for name in possible_names:
        if name.lower() in lookup:
            return lookup[name.lower()]

    return None


def normalize_id(series):
    """Normalize player identifiers without converting missing IDs to strings."""
    result = series.astype("string").str.strip()
    result = result.replace(
        ["", "nan", "None", "null", "<NA>"],
        pd.NA
    )
    return result


def numeric_column(df, possible_names):
    col = find_column(df, possible_names)

    if col is None:
        return pd.Series(0, index=df.index, dtype="float64")

    return pd.to_numeric(df[col], errors="coerce").fillna(0)


def write_csv(df, path):
    df.to_csv(path, index=False)
    print(f"Saved: {path.relative_to(ROOT)} ({len(df):,} rows)")


def safe_unique(series):
    return series.dropna().nunique()


# ============================================================
# 3. INJURY CLASSIFICATION
# ============================================================

# Explicit diagnoses are classified separately from broad body-part labels.
# Generic "knee" and "ankle" descriptions are NOT automatically
# interpreted as ACL tears or specific ankle injuries.

DIAGNOSIS_RULES = [
    (
        "muscle_strain_or_contusion",
        [
            r"\bhamstring\b",
            r"\bgroin\b",
            r"\badductor\b",
            r"\bquadriceps?\b",
            r"\bquad\b",
            r"\bcalf\b",
            r"\bhip flexor\b",
            r"\bhip pointer\b",
        ],
    ),
    (
        "tendon_or_foot_condition",
        [
            r"\bachilles\b",
            r"\bpatellar tendon\b",
            r"\bquadriceps tendon\b",
            r"\bturf toe\b",
            r"\bplantar fasciitis\b",
        ],
    ),
    (
        "ligament_or_joint_stability",
        [
            r"\bacl\b",
            r"\bmcl\b",
            r"\bpcl\b",
            r"\blcl\b",
            r"\blisfranc\b",
            r"\bhigh ankle sprain\b",
            r"\bankle sprain\b",
        ],
    ),
    (
        "cartilage_or_other_soft_tissue",
        [
            r"\bmeniscus\b",
            r"\blabrum\b",
            r"\bit band\b",
            r"\bbursitis\b",
        ],
    ),
]

EXCLUDED_PATTERNS = [
    r"\bshoulder\b",
    r"\belbow\b",
    r"\bwrist\b",
    r"\bhand\b",
    r"\bfinger\b",
    r"\bneck\b",
    r"\bback\b",
    r"\bchest\b",
    r"\boblique\b",
    r"\bcore\b",
    r"\bconcussion\b",
    r"\bfracture\b",
    r"\bbroken\b",
]

BROAD_LOWER_BODY = [
    r"\bknee\b",
    r"\bankle\b",
    r"\bfoot\b",
    r"\bhip\b",
    r"\bleg\b",
    r"\bthigh\b",
]


def classify_diagnosis(text):
    """
    Classify only terminology explicitly present in the source.
    Return a broad-review category when specificity is insufficient.
    """
    value = str(text).lower()

    if value in ("", "nan", "none", "<na>"):
        return "unclassified"

    if any(re.search(p, value) for p in EXCLUDED_PATTERNS):
        return "excluded_or_out_of_scope"

    for category, patterns in DIAGNOSIS_RULES:
        if any(re.search(p, value) for p in patterns):
            return category

    if any(re.search(p, value) for p in BROAD_LOWER_BODY):
        return "lower_body_unspecified"

    return "unclassified"


def extract_explicit_terms(text):
    """Retain the original diagnosis wording for subsequent human review."""
    value = str(text).strip()

    if value.lower() in ("", "nan", "none", "<na>"):
        return ""

    return value


# ============================================================
# 4. LOAD EXISTING DATA
# ============================================================

print("\n" + "=" * 72)
print("GRIDIRONHEALTH: FINAL RESEARCH DATASET PREPARATION")
print("=" * 72)

for key in ["injuries", "snaps", "schedules", "players", "candidates"]:
    require_file(FILES[key])

injuries = pd.read_parquet(FILES["injuries"])
snaps = pd.read_parquet(FILES["snaps"])
schedules = pd.read_parquet(FILES["schedules"])
players = pd.read_parquet(FILES["players"])
candidates = pd.read_csv(FILES["candidates"])

if FILES["crosswalk"].exists():
    crosswalk = pd.read_csv(FILES["crosswalk"])
else:
    crosswalk = pd.DataFrame()

print("\n[1/8] SOURCE DATA LOADED")

print(f"Injury report rows: {len(injuries):,}")
print(f"Snap count rows: {len(snaps):,}")
print(f"Schedule rows: {len(schedules):,}")
print(f"Player registry rows: {len(players):,}")
print(f"Candidate report rows: {len(candidates):,}")


# ============================================================
# 5. PLAYER ID CROSSWALK AUDIT
# ============================================================

print("\n[2/8] PLAYER ID CROSSWALK AUDIT")

snap_pfr = find_column(
    snaps,
    ["pfr_player_id", "pfr_id"]
)

crosswalk_pfr = find_column(
    crosswalk,
    ["pfr_id", "pfr_player_id"]
) if not crosswalk.empty else None

crosswalk_gsis = find_column(
    crosswalk,
    ["gsis_id", "gsis_player_id"]
) if not crosswalk.empty else None

crosswalk_audit_rows = []

if crosswalk_pfr and crosswalk_gsis:

    crosswalk["normalized_pfr_id"] = normalize_id(
        crosswalk[crosswalk_pfr]
    )

    crosswalk["normalized_gsis_id"] = normalize_id(
        crosswalk[crosswalk_gsis]
    )

    valid_crosswalk = crosswalk.dropna(
        subset=["normalized_pfr_id", "normalized_gsis_id"]
    ).copy()

    pfr_counts = (
        valid_crosswalk.groupby("normalized_pfr_id")
        ["normalized_gsis_id"].nunique()
    )

    gsis_counts = (
        valid_crosswalk.groupby("normalized_gsis_id")
        ["normalized_pfr_id"].nunique()
    )

    ambiguous_pfr = set(pfr_counts[pfr_counts > 1].index)
    duplicate_pfr = set(pfr_counts[pfr_counts > 1].index)
    duplicate_gsis = set(gsis_counts[gsis_counts > 1].index)

    valid_crosswalk = valid_crosswalk[
        ~valid_crosswalk["normalized_pfr_id"].isin(ambiguous_pfr)
    ].drop_duplicates(
        subset=["normalized_pfr_id"]
    )

    crosswalk_map = valid_crosswalk.set_index(
        "normalized_pfr_id"
    )["normalized_gsis_id"]

    crosswalk_audit_rows = [
        ["crosswalk_rows", len(crosswalk)],
        ["valid_identifier_pairs", len(valid_crosswalk)],
        ["missing_pfr_ids", int(crosswalk["normalized_pfr_id"].isna().sum())],
        ["missing_gsis_ids", int(crosswalk["normalized_gsis_id"].isna().sum())],
        ["pfr_ids_mapping_to_multiple_gsis", len(duplicate_pfr)],
        ["gsis_ids_mapping_to_multiple_pfr", len(duplicate_gsis)],
        ["unique_valid_pfr_ids", safe_unique(valid_crosswalk["normalized_pfr_id"])],
        ["unique_valid_gsis_ids", safe_unique(valid_crosswalk["normalized_gsis_id"])],
    ]

else:
    crosswalk_map = pd.Series(dtype="string")

    crosswalk_audit_rows = [
        ["crosswalk_available", 0],
        ["crosswalk_mapping_columns_found", 0],
    ]

crosswalk_audit = pd.DataFrame(
    crosswalk_audit_rows,
    columns=["audit_metric", "value"]
)

write_csv(crosswalk_audit, OUTPUTS["crosswalk_audit"])


# ============================================================
# 6. PLAYER-GAME SNAP HISTORY
# ============================================================

print("\n[3/8] BUILDING PLAYER-GAME SNAP HISTORY")

snap_season = find_column(snaps, ["season"])
snap_week = find_column(snaps, ["week"])
snap_game = find_column(snaps, ["game_id", "gsis_game_id"])
snap_type = find_column(snaps, ["game_type", "season_type"])
snap_player = find_column(snaps, ["player", "player_name", "full_name"])
snap_team = find_column(snaps, ["team"])
snap_position = find_column(snaps, ["position"])

if snap_pfr is None or snap_season is None:
    raise ValueError(
        "Snap data must contain a player registry ID and season column."
    )

game_history = pd.DataFrame(index=snaps.index)

game_history["season"] = pd.to_numeric(
    snaps[snap_season], errors="coerce"
).astype("Int64")

game_history["week"] = (
    pd.to_numeric(snaps[snap_week], errors="coerce").astype("Int64")
    if snap_week else pd.Series(pd.NA, index=snaps.index, dtype="Int64")
)

game_history["game_id"] = (
    snaps[snap_game].astype("string")
    if snap_game else pd.Series(pd.NA, index=snaps.index, dtype="string")
)

game_history["game_type"] = (
    snaps[snap_type].astype("string")
    if snap_type else pd.Series(pd.NA, index=snaps.index, dtype="string")
)

game_history["pfr_player_id"] = normalize_id(snaps[snap_pfr])

game_history["gsis_id"] = (
    game_history["pfr_player_id"].map(crosswalk_map)
    if not crosswalk_map.empty
    else pd.Series(pd.NA, index=snaps.index, dtype="string")
)

game_history["player_name"] = (
    snaps[snap_player].astype("string")
    if snap_player else pd.Series(pd.NA, index=snaps.index, dtype="string")
)

game_history["position"] = (
    snaps[snap_position].astype("string")
    if snap_position else pd.Series(pd.NA, index=snaps.index, dtype="string")
)

game_history["team"] = (
    snaps[snap_team].astype("string")
    if snap_team else pd.Series(pd.NA, index=snaps.index, dtype="string")
)

game_history["offensive_snaps"] = numeric_column(
    snaps, ["offense_snaps", "offensive_snaps"]
)

game_history["defensive_snaps"] = numeric_column(
    snaps, ["defense_snaps", "defensive_snaps"]
)

game_history["special_teams_snaps"] = numeric_column(
    snaps, ["st_snaps", "special_teams_snaps"]
)

game_history["total_snaps"] = (
    game_history["offensive_snaps"]
    + game_history["defensive_snaps"]
    + game_history["special_teams_snaps"]
)

game_history["season"] = game_history["season"].astype("Int64")

# Keep game types distinct. Do not mix regular season and postseason totals.
game_history = game_history[
    game_history["season"].isin(SEASONS)
].copy()

game_history["game_type"] = (
    game_history["game_type"].fillna("UNKNOWN")
)

# Preserve individual player-game records.
# Group duplicate player-game rows only when their identifying fields match.
game_keys = [
    "season",
    "game_type",
    "week",
    "game_id",
    "gsis_id",
    "pfr_player_id",
    "player_name",
    "position",
    "team",
]

game_history = (
    game_history.groupby(
        game_keys,
        dropna=False,
        as_index=False
    )[
        [
            "offensive_snaps",
            "defensive_snaps",
            "special_teams_snaps",
            "total_snaps",
        ]
    ].sum()
)

write_csv(game_history, OUTPUTS["game_history"])

# Identify unmatched player-game records for investigation.
unmatched = game_history[
    game_history["gsis_id"].isna()
].copy()

write_csv(unmatched, OUTPUTS["unmatched_snaps"])


# ============================================================
# 7. EVENT-LEVEL CANDIDATE INJURY LEDGER
# ============================================================

print("\n[4/8] BUILDING INJURY CANDIDATE LEDGER")

injury_fields = [
    "report_primary_injury",
    "report_secondary_injury",
    "practice_primary_injury",
    "practice_secondary_injury",
]

available_injury_fields = [
    col for col in injury_fields
    if col in candidates.columns
]

if not available_injury_fields:
    raise ValueError(
        "No recognized injury description columns were found "
        "in injury_keyword_candidates.csv."
    )

ledger = candidates.copy()

ledger.insert(
    0,
    "candidate_row_id",
    np.arange(1, len(ledger) + 1)
)

ledger["candidate_source_fields"] = ""
ledger["candidate_diagnosis_text"] = ""
ledger["diagnosis_category"] = "unclassified"
ledger["season_ending_verified"] = False
ledger["verification_status"] = "unverified"

for idx, row in ledger.iterrows():

    matched_fields = []
    matched_values = []

    for field in available_injury_fields:

        value = row[field]

        if pd.isna(value):
            continue

        value = str(value).strip()

        if value and value.lower() not in ("nan", "none", "null"):
            matched_fields.append(field)
            matched_values.append(value)

    ledger.at[idx, "candidate_source_fields"] = "|".join(
        matched_fields
    )

    ledger.at[idx, "candidate_diagnosis_text"] = " | ".join(
        matched_values
    )

    # Explicit diagnosis classification.
    # Multiple distinct descriptions are preserved rather than merged
    # into an invented single diagnosis.
    categories = list(dict.fromkeys(
        classify_diagnosis(value)
        for value in matched_values
    ))

    if not categories:
        category = "unclassified"
    elif len(categories) == 1:
        category = categories[0]
    else:
        category = "multiple_descriptions_review_required"

    ledger.at[idx, "diagnosis_category"] = category

# Normalize identifiers and dates where possible.
candidate_gsis = find_column(
    ledger,
    ["gsis_id", "gsis_player_id"]
)

candidate_season = find_column(
    ledger,
    ["season"]
)

if candidate_gsis:
    ledger["normalized_gsis_id"] = normalize_id(
        ledger[candidate_gsis]
    )
else:
    ledger["normalized_gsis_id"] = pd.NA

if candidate_season:
    ledger["normalized_season"] = pd.to_numeric(
        ledger[candidate_season], errors="coerce"
    ).astype("Int64")
else:
    ledger["normalized_season"] = pd.Series(
        pd.NA, index=ledger.index, dtype="Int64"
    )

write_csv(ledger, OUTPUTS["candidate_ledger"])


# ============================================================
# 8. DIAGNOSIS AND WORKLOAD COVERAGE SUMMARIES
# ============================================================

print("\n[5/8] GENERATING DIAGNOSIS AND WORKLOAD SUMMARIES")

diagnosis_summary = (
    ledger.groupby(
        ["normalized_season", "diagnosis_category"],
        dropna=False
    )
    .size()
    .reset_index(name="candidate_report_rows")
    .sort_values(
        ["normalized_season", "candidate_report_rows"],
        ascending=[True, False]
    )
)

write_csv(
    diagnosis_summary,
    OUTPUTS["diagnosis_summary"]
)

# Coverage means that a player-season has at least one matching
# snap-history record. It does NOT mean that those snaps occurred
# before the injury.

candidate_groups = (
    ledger.groupby(
        ["normalized_gsis_id", "normalized_season"],
        dropna=False
    )
    .agg(
        candidate_report_rows=("candidate_row_id", "count"),
        candidate_diagnosis_descriptions=(
            "candidate_diagnosis_text",
            lambda x: " | ".join(
                sorted(set(v for v in x if v))
            )
        ),
    )
    .reset_index()
)

snap_coverage = (
    game_history.dropna(subset=["gsis_id"])
    .groupby(["gsis_id", "season"])
    .agg(
        available_game_records=("game_id", "count"),
        total_season_snaps=("total_snaps", "sum"),
        offensive_season_snaps=("offensive_snaps", "sum"),
        defensive_season_snaps=("defensive_snaps", "sum"),
        special_teams_season_snaps=("special_teams_snaps", "sum"),
    )
    .reset_index()
)

coverage = candidate_groups.merge(
    snap_coverage,
    left_on=["normalized_gsis_id", "normalized_season"],
    right_on=["gsis_id", "season"],
    how="left"
)

coverage["has_snap_history"] = (
    coverage["available_game_records"].notna()
)

coverage["workload_coverage_status"] = np.where(
    coverage["normalized_season"].eq(2012),
    "unavailable_2012_snap_data",
    np.where(
        coverage["has_snap_history"],
        "snap_history_available",
        "no_matched_snap_history"
    )
)

coverage = coverage.drop(
    columns=["gsis_id", "season"],
    errors="ignore"
)

write_csv(coverage, OUTPUTS["coverage"])


# ============================================================
# 9. EVENT-LEVEL VERIFICATION TEMPLATE
# ============================================================

print("\n[6/8] PREPARING EVENT-LEVEL VERIFICATION TEMPLATE")

verification_columns = [
    "injury_id",
    "player_id",
    "player_name",
    "position",
    "team",
    "season",
    "injury_category",
    "injury_diagnosis",
    "injury_date",
    "injury_date_confidence",
    "season_ending",
    "season_ending_evidence_url",
    "injury_evidence_url",
    "verification_status",
    "last_game_date",
    "offensive_snaps_before_injury",
    "defensive_snaps_before_injury",
    "special_teams_snaps_before_injury",
    "return_game_date",
    "games_missed",
    "return_evidence_url",
    "research_notes",
]

template_path = OUTPUTS["verification_template"]

if not template_path.exists():
    template = pd.DataFrame(columns=verification_columns)
    write_csv(template, template_path)
else:
    print(
        "Existing verification template preserved; "
        "no existing research entries overwritten."
    )

# The verified master is also protected from accidental overwriting.
verified_master = PROCESSED / "verified_injury_master.csv"

if not verified_master.exists():
    pd.DataFrame(
        columns=verification_columns
    ).to_csv(verified_master, index=False)


# ============================================================
# 10. FINAL QUALITY REPORT
# ============================================================

print("\n[7/8] BUILDING FINAL QUALITY REPORT")

def season_counts(df, column):
    if column not in df.columns:
        return "Season column unavailable."

    counts = df[column].value_counts(dropna=False).sort_index()

    return "\n".join(
        f"  {season}: {count:,}"
        for season, count in counts.items()
    )


report = []

report.append("=" * 72)
report.append("GRIDIRONHEALTH: FINAL DATA QUALITY REPORT")
report.append("=" * 72)

report.append("\nPROJECT SCOPE")
report.append("NFL seasons: 2012-2025")
report.append("Focus: season-ending lower-body soft-tissue injuries")
report.append("Verified event count must be established independently.")

report.append("\nSOURCE DATA")
report.append(f"Injury report rows: {len(injuries):,}")
report.append(f"Candidate report rows: {len(candidates):,}")
report.append(f"Player registry rows: {len(players):,}")
report.append(f"Snap count source rows: {len(snaps):,}")
report.append(f"Schedule rows: {len(schedules):,}")

report.append("\nPLAYER-GAME SNAP HISTORY")
report.append(f"Player-game records: {len(game_history):,}")
report.append(f"Unmatched player-game records: {len(unmatched):,}")
report.append(
    f"Records with mapped GSIS ID: "
    f"{game_history['gsis_id'].notna().sum():,}"
)

report.append("\nSNAP HISTORY BY GAME TYPE")
report.append(
    season_counts(game_history, "game_type")
)

report.append("\nSNAP HISTORY BY SEASON")
report.append(
    season_counts(game_history, "season")
)

report.append("\nCANDIDATE LEDGER")
report.append(f"Candidate report rows: {len(ledger):,}")
report.append(
    f"Unique candidate player-season groups: {len(candidate_groups):,}"
)

report.append("\nDIAGNOSIS CLASSIFICATION")
report.append(
    ledger["diagnosis_category"]
    .value_counts(dropna=False)
    .to_string()
)

report.append("\nCANDIDATE WORKLOAD COVERAGE")
report.append(
    coverage["workload_coverage_status"]
    .value_counts(dropna=False)
    .to_string()
)

report.append(
    f"\nCandidate groups with snap history: "
    f"{coverage['has_snap_history'].sum():,}"
)

report.append(
    f"Candidate groups without snap history: "
    f"{(~coverage['has_snap_history']).sum():,}"
)

report.append("\nPLAYER ID CROSSWALK AUDIT")
report.append(
    crosswalk_audit.to_string(index=False)
)

report.append("\nIMPORTANT DATA LIMITATIONS")
report.append(
    "- Injury report rows are not unique injury events."
)
report.append(
    "- Practice reports and game reports are separate observations."
)
report.append(
    "- Generic knee/ankle labels do not establish specific diagnoses."
)
report.append(
    "- Report status 'Out' does not establish season-ending status."
)
report.append(
    "- Report modification dates do not establish injury onset dates."
)
report.append(
    "- Season workload totals are not pre-injury workload."
)
report.append(
    "- Pre-injury workload requires verified injury dates and "
    "individual player-game histories."
)
report.append(
    "- 2012 snap-count coverage is unavailable in the collected source."
)
report.append(
    "- Return-to-play requires independent evidence of a subsequent "
    "NFL game appearance."
)
report.append(
    "- Season-ending status must be independently verified for every "
    "injury event."
)

report.append("\nVERIFICATION STATUS")
report.append(
    "This pipeline prepares candidates and research infrastructure. "
    "It does not automatically certify any injury as season-ending."
)

report.append("\n" + "=" * 72)
report.append("END OF REPORT")
report.append("=" * 72)

with open(
    OUTPUTS["quality_report"],
    "w",
    encoding="utf-8"
) as f:
    f.write("\n".join(report))

print(f"Saved: {OUTPUTS['quality_report'].relative_to(ROOT)}")


# ============================================================
# 11. FINAL EXECUTION SUMMARY
# ============================================================

print("\n[8/8] FINAL EXECUTION SUMMARY")

print("\n" + "=" * 72)
print("GRIDIRONHEALTH RESEARCH PREPARATION COMPLETE")
print("=" * 72)

for name, path in OUTPUTS.items():
    if path.exists():
        print(f"{name}: {path.relative_to(ROOT)}")

print("\nKey counts:")
print(f"Candidate rows: {len(ledger):,}")
print(f"Player-game records: {len(game_history):,}")
print(f"Unmatched snap records: {len(unmatched):,}")
print(f"Candidate player-season groups: {len(coverage):,}")

print("\nIMPORTANT:")
print("No season-ending injuries have been automatically verified.")
print("Human evidence review remains necessary.")

print("\nGRIDIRONHEALTH PIPELINE FINISHED SUCCESSFULLY.")
