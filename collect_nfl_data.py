from pathlib import Path
import re
import csv
import sys
import traceback
import nflreadpy as nfl
import polars as pl

"""
GRIDIRONHEALTH
NFL DATA COLLECTION PIPELINE

Research period: 2012-2025
Scope: Season-ending lower-body soft-tissue injuries

This program:
1. Downloads six NFL datasets.
2. Saves original datasets in Parquet format.
3. Screens injury-report text against the project taxonomy.
4. Exports potential injury matches for further verification.
5. Creates a template for the verified master dataset.

IMPORTANT:
A keyword match does not establish that an injury
was season-ending. All final cases require evidence.
"""




# ==================================================
# 1. PROJECT CONFIGURATION
# ==================================================

START_SEASON = 2012
END_SEASON = 2025

SEASONS = list(range(START_SEASON, END_SEASON + 1))

PROJECT_DIR = Path(__file__).resolve().parent

RAW_DIR = PROJECT_DIR / "data" / "raw"
PROCESSED_DIR = PROJECT_DIR / "data" / "processed"

RAW_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)


# ==================================================
# 2. INJURY TAXONOMY
# ==================================================

INJURY_TAXONOMY = {

    "Muscle Strains & Contusions": [
        "hamstring",
        "groin",
        "adductor",
        "quadriceps",
        "quad",
        "calf",
        "hip flexor",
        "hip pointer",
    ],

    "Tendon Injuries": [
        "achilles",
        "patellar tendon",
        "quadriceps tendon",
        "turf toe",
        "plantar fasciitis",
    ],

    "Ligament Sprains & Tears": [
        "ACL",
        "MCL",
        "PCL",
        "LCL",
        "low ankle sprain",
        "high ankle sprain",
        "ankle sprain",
        "lisfranc",
    ],

    "Cartilage & Other Soft Tissue": [
        "meniscus",
        "hip labrum",
        "labral tear",
        "IT band",
        "iliotibial",
        "bursitis",
    ],
}


# Build searchable patterns.
ALL_TERMS = [
    term
    for terms in INJURY_TAXONOMY.values()
    for term in terms
]

INJURY_REGEX = (
    "(?i)("
    + "|".join(re.escape(term) for term in ALL_TERMS)
    + ")"
)


# ==================================================
# 3. DATASET SAVING
# ==================================================

def save_dataset(name, dataframe):

    """Save a raw NFL dataset without modifying its contents."""

    output_path = RAW_DIR / f"{name}.parquet"

    dataframe.write_parquet(output_path)

    print(f"\nSaved {name}")
    print(f"Rows: {dataframe.height:,}")
    print(f"Columns: {dataframe.width}")
    print(f"Location: {output_path}")

    return dataframe


# ==================================================
# 4. DOWNLOAD NFL DATA
# ==================================================

def collect_nfl_data():

    """Download all required NFL datasets."""

    print("\n" + "=" * 55)
    print("GRIDIRONHEALTH: NFL DATA COLLECTION")
    print("=" * 55)

    print(f"Research seasons: {START_SEASON}-{END_SEASON}")
    print(f"Number of seasons: {len(SEASONS)}")

    # Each loader retrieves its respective dataset.
    loaders = {

        "injuries": lambda: nfl.load_injuries(
            seasons=SEASONS
        ),

        "snap_counts": lambda: nfl.load_snap_counts(
            seasons=SEASONS
        ),

        "schedules": lambda: nfl.load_schedules(
            seasons=SEASONS
        ),

        "players": lambda: nfl.load_players(),

        "rosters": lambda: nfl.load_rosters(
            seasons=SEASONS
        ),

        "weekly_rosters": lambda: nfl.load_rosters_weekly(
            seasons=SEASONS
        ),
    }

    datasets = {}

    for name, loader in loaders.items():

        print("\n" + "-" * 45)
        print(f"Downloading: {name}")
        print("-" * 45)

        try:

            dataframe = loader()

            if not isinstance(dataframe, pl.DataFrame):
                dataframe = pl.DataFrame(dataframe)

            datasets[name] = save_dataset(
                name,
                dataframe
            )

        except Exception as error:

            print(f"\nERROR downloading {name}: {error}")

            print(
                "The collection process has stopped "
                "to avoid an incomplete dataset."
            )

            raise

    return datasets


# ==================================================
# 5. SCREEN INJURY REPORTS
# ==================================================

def identify_injury_candidates(injuries):

    """
    Identify potential lower-body injury matches.

    This is a screening process, not season-ending
    injury verification.
    """

    print("\n" + "=" * 55)
    print("SCREENING INJURY REPORTS")
    print("=" * 55)

    print("\nAvailable injury-report columns:")
    print(injuries.columns)

    # Identify columns likely to contain injury information.
    injury_columns = [

        column
        for column in injuries.columns

        if any(
            keyword in column.lower()
            for keyword in [
                "injury",
                "body_part",
                "description",
            ]
        )
    ]

    if not injury_columns:

        print(
            "\nWARNING: No recognizable injury text "
            "columns were found."
        )

        print(
            "Raw injury data has still been saved. "
            "Inspect its columns before screening."
        )

        return None

    print("\nScreening these columns:")
    print(injury_columns)

    # Combine available injury-related fields.
    injuries = injuries.with_columns(

        pl.concat_str(
            [
                pl.col(column).cast(pl.String)
                for column in injury_columns
            ],
            separator=" | ",
            ignore_nulls=True,
        ).alias("screening_text")

    )

    # Find records containing at least one taxonomy term.
    candidates = injuries.filter(

        pl.col("screening_text").str.contains(
            INJURY_REGEX
        )

    )

    # Export potential matches.
    output_path = (
        PROCESSED_DIR /
        "injury_keyword_candidates.csv"
    )

    candidates.write_csv(output_path)

    print("\nSCREENING RESULTS")
    print("-" * 45)

    print(f"Original injury records: {injuries.height:,}")
    print(f"Potential matches: {candidates.height:,}")

    print(f"\nCandidate file saved to: {output_path}")

    return candidates


# ==================================================
# 6. CREATE VERIFIED MASTER DATASET TEMPLATE
# ==================================================

def create_master_dataset_template():

    """
    Create the structure for the final verified
    season-ending injury database.
    """

    columns = [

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

    output_path = (
        PROCESSED_DIR /
        "verified_injury_master.csv"
    )

    # Never overwrite an existing master dataset.
    if output_path.exists():

        print(
            "\nExisting master dataset found. "
            "It will not be overwritten."
        )

        return

    with open(
        output_path,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.writer(file)
        writer.writerow(columns)

    print(
        f"\nCreated master dataset template: {output_path}"
    )


# ==================================================
# 7. MAIN EXECUTION
# ==================================================

def main():

    print("\nStarting GridironHealth...")

    print(f"Python version: {sys.version.split()[0]}")

    print(f"Project directory: {PROJECT_DIR}")

    # Download all six datasets.
    datasets = collect_nfl_data()

    # Screen injury reports.
    identify_injury_candidates(
        datasets["injuries"]
    )

    # Create final database structure.
    create_master_dataset_template()

    print("\n" + "=" * 55)
    print("GRIDIRONHEALTH COLLECTION COMPLETE")
    print("=" * 55)

    print("\nRaw NFL datasets:")
    print(RAW_DIR)

    print("\nProcessed research files:")
    print(PROCESSED_DIR)

    print(
        "\nReminder: Keyword candidates require "
        "independent season-ending verification."
    )


if __name__ == "__main__":

    try:
        main()

    except Exception:

        print("\nDATA COLLECTION FAILED.")
        traceback.print_exc()

        sys.exit(1)