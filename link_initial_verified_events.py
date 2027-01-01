
from pathlib import Path
import polars as pl

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"

START_SEASON = 2013
END_SEASON = 2025

# ------------------------------------------------------------
# INITIAL INDEPENDENTLY RESEARCHED INJURY EVENTS
# ------------------------------------------------------------

EVENTS = [
    {
        "player": "Von Miller",
        "season": 2013,
        "team": "DEN",
        "opponent": "HOU",
        "week": 16,
        "injury_date": "2013-12-22",
        "diagnosis": "Right ACL tear",
        "source_1": (
            "https://www.denverbroncos.com/news/"
            "miller-out-for-season-with-torn-acl-12247774"
        ),
        "source_2": (
            "https://www.nfl.com/news/"
            "denver-broncos-von-miller-tears-acl-out-for-season-0ap2000000303319"
        ),
    },
    {
        "player": "Travis Benjamin",
        "season": 2013,
        "team": "CLE",
        "opponent": "KC",
        "week": 8,
        "injury_date": "2013-10-27",
        "diagnosis": "ACL tear; side not independently established",
        "source_1": (
            "https://www.nfl.com/news/"
            "travis-benjamin-tears-acl-out-for-cleveland-browns-0ap2000000271347"
        ),
        "source_2": (
            "https://www.clevelandbrowns.com/team/transactions/2013"
        ),
    },
]

# ------------------------------------------------------------
# LOAD DATA
# ------------------------------------------------------------

snap_path = (
    PROCESSED / "player_game_snap_history_2013_2025.csv"
)
schedule_path = RAW / "schedules.parquet"
ledger_path = (
    PROCESSED / "injury_candidate_ledger_2013_2025.csv"
)

for path in [snap_path, schedule_path, ledger_path]:
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")

snaps = pl.read_csv(snap_path, infer_schema_length=10000)
schedule = pl.read_parquet(schedule_path)
ledger = pl.read_csv(ledger_path, infer_schema_length=10000)

SNAP_COLUMNS = [
    "offensive_snaps",
    "defensive_snaps",
    "special_teams_snaps",
    "total_snaps",
]

# Include regular season and all postseason rounds.
# Preseason is not represented in the available snap data.
NFL_GAME_TYPES = ["REG", "WC", "DIV", "CON", "SB"]

# ------------------------------------------------------------
# ATTACH SCHEDULE INFORMATION TO PLAYER-GAME SNAP RECORDS
# ------------------------------------------------------------

schedule_lookup = schedule.select([
    "game_id",
    "season",
    "game_type",
    "week",
    "gameday",
    "home_team",
    "away_team",
])

games = (
    snaps
    .join(
        schedule_lookup,
        on="game_id",
        how="left",
    )
    .with_columns(
        pl.col("gameday")
        .cast(pl.String)
        .str.to_date("%Y-%m-%d", strict=False)
        .alias("game_date")
    )
)

# ------------------------------------------------------------
# HELPER FUNCTIONS
# ------------------------------------------------------------

def known_sum(df, column):
    """Sum available values without treating missing data as zero."""
    values = df[column].drop_nulls().to_list()

    if not values:
        return None

    return sum(values)


def workload_summary(df, prefix):
    """Calculate workload totals by snap category."""
    result = {}

    for column in SNAP_COLUMNS:
        result[f"{prefix}_{column}"] = known_sum(df, column)

    return result


def first_value(df, column):
    if df.height == 0:
        return None

    return df[column][0]


# ------------------------------------------------------------
# PROCESS EVENTS
# ------------------------------------------------------------

results = []

print("=" * 85)
print("GRIDIRONHEALTH: INITIAL VERIFIED EVENT LINKAGE")
print(f"Official scope: {START_SEASON}-{END_SEASON}")
print("=" * 85)

for event in EVENTS:

    player = event["player"]
    injury_date = pl.Series(
        [event["injury_date"]]
    ).str.to_date("%Y-%m-%d")[0]

    print("\n" + "=" * 85)
    print(f"PLAYER: {player}")
    print(f"INJURY: {event['diagnosis']}")
    print(f"DATE: {event['injury_date']}")
    print("=" * 85)

    # --------------------------------------------------------
    # 1. MATCH THE INJURY GAME TO THE NFL SCHEDULE
    # --------------------------------------------------------

    game = schedule.filter(
        (pl.col("season") == event["season"])
        & (pl.col("game_type") == "REG")
        & (pl.col("week") == event["week"])
        & (
            (
                (pl.col("away_team") == event["team"])
                & (pl.col("home_team") == event["opponent"])
            )
            | (
                (pl.col("home_team") == event["team"])
                & (pl.col("away_team") == event["opponent"])
            )
        )
    )

    if game.height != 1:
        print(
            f"SCHEDULE MATCH ERROR: "
            f"{game.height} matching games found."
        )
        continue

    game_info = game.row(0, named=True)
    injury_game_id = game_info["game_id"]

    print("\nINJURY GAME:")
    print(
        game.select([
            "game_id",
            "gameday",
            "game_type",
            "week",
            "away_team",
            "home_team",
        ])
    )

    # --------------------------------------------------------
    # 2. IDENTIFY PLAYER AND GSIS ID
    # --------------------------------------------------------

    player_games = (
        games
        .filter(
            (pl.col("season") == event["season"])
            & (
                pl.col("player_name")
                .str.to_lowercase()
                .str.strip_chars()
                == player.lower()
            )
        )
        .sort("game_date")
    )

    ids = (
        player_games
        .select("gsis_id")
        .unique()
        ["gsis_id"]
        .drop_nulls()
        .to_list()
    )

    print("\nPLAYER GSIS ID(S):", ids)

    if len(ids) != 1:
        print(
            "PLAYER ID ISSUE: Expected exactly one GSIS ID. "
            "Manual identity review required."
        )
        continue

    gsis_id = ids[0]

    # --------------------------------------------------------
    # 3. INSPECT THE INJURY-GAME SNAP RECORD
    # --------------------------------------------------------

    injury_game_snaps = player_games.filter(
        pl.col("game_id") == injury_game_id
    )

    print("\nINJURY-GAME SNAP RECORD:")

    if injury_game_snaps.height:
        print(
            injury_game_snaps.select([
                "player_name",
                "gsis_id",
                "game_id",
                "game_date",
                *SNAP_COLUMNS,
            ])
        )
    else:
        print("No player-game snap record found.")

    # --------------------------------------------------------
    # 4. CALCULATE PRE-INJURY REGULAR-SEASON WORKLOAD
    #
    # Exclude the injury game because exact injury timing
    # within the game is not established.
    # --------------------------------------------------------

    pre_injury = (
        player_games
        .filter(
            (pl.col("game_type") == "REG")
            & (pl.col("game_date") < injury_date)
        )
        .sort("game_date")
    )

    last_three = pre_injury.tail(3)
    last_five = pre_injury.tail(5)

    print("\nPRE-INJURY REGULAR-SEASON GAMES:")
    print(
        pre_injury.select([
            "game_date",
            "week",
            "game_id",
            *SNAP_COLUMNS,
        ])
    )

    print("\nPRE-INJURY TOTAL WORKLOAD:")
    print(workload_summary(pre_injury, "pre_injury"))

    print("\nLAST THREE GAMES:")
    print(workload_summary(last_three, "last_3"))

    print("\nLAST FIVE GAMES:")
    print(workload_summary(last_five, "last_5"))

    # --------------------------------------------------------
    # 5. FIND FIRST SUBSEQUENT RECORDED NFL APPEARANCE
    #
    # Use GSIS ID, not player name.
    # Include regular season and postseason.
    # Preseason is not available in the current snap source.
    # --------------------------------------------------------

    subsequent_games = (
        games
        .filter(
            (pl.col("gsis_id") == gsis_id)
            & (pl.col("game_date") > injury_date)
            & (pl.col("game_type").is_in(NFL_GAME_TYPES))
            & (pl.col("total_snaps") > 0)
        )
        .sort("game_date")
    )

    print(
        "\nFIRST SUBSEQUENT RECORDED REGULAR-SEASON/"
        "POSTSEASON APPEARANCE:"
    )

    if subsequent_games.height:
        first_return = subsequent_games.head(1)

        print(
            first_return.select([
                "season",
                "game_type",
                "week",
                "game_date",
                "game_id",
                "team",
                "total_snaps",
            ])
        )

        return_info = first_return.row(0, named=True)

    else:
        return_info = {}
        print("No subsequent recorded appearance found.")

    # --------------------------------------------------------
    # 6. CHECK INJURY REPORT CANDIDATE LEDGER
    # --------------------------------------------------------

    report_matches = ledger.filter(
        (pl.col("season") == event["season"])
        & (
            pl.col("full_name")
            .str.to_lowercase()
            .str.strip_chars()
            == player.lower()
        )
    )

    print("\nINJURY-REPORT CANDIDATE MATCHES:")
    print("Rows:", report_matches.height)

    if report_matches.height:
        print(
            report_matches.select([
                "candidate_row_id",
                "season",
                "team",
                "week",
                "report_primary_injury",
                "report_secondary_injury",
                "practice_primary_injury",
                "practice_secondary_injury",
                "date_modified",
            ])
        )

    # --------------------------------------------------------
    # 7. BUILD EVENT-LEVEL LINKAGE RECORD
    # --------------------------------------------------------

    record = {
        "player_name": player,
        "season": event["season"],
        "gsis_id": gsis_id,
        "diagnosis": event["diagnosis"],
        "injury_date": event["injury_date"],
        "injury_game_id": injury_game_id,
        "injury_game_week": event["week"],
        "injury_game_type": game_info["game_type"],
        "injury_game_snap_records": injury_game_snaps.height,
        "pre_injury_regular_season_games": pre_injury.height,
        "candidate_report_rows_same_season": report_matches.height,

        "first_return_date": return_info.get("game_date"),
        "first_return_season": return_info.get("season"),
        "first_return_game_type": return_info.get("game_type"),
        "first_return_week": return_info.get("week"),
        "first_return_game_id": return_info.get("game_id"),
        "first_return_team": return_info.get("team"),
        "first_return_total_snaps": return_info.get("total_snaps"),

        "return_measure_definition": (
            "First subsequent regular-season or postseason "
            "game with at least one recorded snap in the "
            "available snap-count dataset. Preseason coverage "
            "is unavailable."
        ),

        "pre_injury_workload_definition": (
            "Regular-season snaps in completed games before "
            "the injury date. Injury-game snaps excluded."
        ),

        "diagnosis_source": event["source_1"],
        "season_ending_source": event["source_2"],
    }

    record.update(workload_summary(pre_injury, "pre_injury"))
    record.update(workload_summary(last_three, "last_3"))
    record.update(workload_summary(last_five, "last_5"))

    results.append(record)


# ------------------------------------------------------------
# 8. SAVE RESULTS
# ------------------------------------------------------------

if results:

    output = pl.DataFrame(results)

    output_path = (
        PROCESSED / "initial_verified_event_linkage.csv"
    )

    output.write_csv(output_path)

    print("\n" + "=" * 85)
    print("EVENT LINKAGE COMPLETE")
    print("=" * 85)

    print(output)
    print(f"\nSaved: {output_path}")

else:
    print("\nNo event linkage records were generated.")

