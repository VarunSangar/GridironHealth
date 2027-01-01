"""
GRIDIRONHEALTH
Build the 2013-2025 evidence-backed injury research registry.

This script:
1. Preserves candidate injury-report observations in a review queue.
2. Creates an evidence-entry template.
3. Validates independently researched injury-event evidence.
4. Links verified events to pre-injury snap workload.
5. Identifies the first subsequent regular/postseason game with snaps.

IMPORTANT:
The script does not independently verify source URLs or decide whether
an injury was season-ending. Those decisions require researcher review.
"""

from pathlib import Path
from collections import defaultdict
from datetime import datetime
import csv
import hashlib


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parent
PROCESSED = ROOT / "data" / "processed"

START_SEASON = 2013
END_SEASON = 2025

CANDIDATES_FILE = PROCESSED / "injury_candidate_ledger_2013_2025.csv"
SNAPS_FILE = PROCESSED / "player_game_snap_history_2013_2025.csv"
SCHEDULE_FILE = PROCESSED / "schedule_2013_2025.csv"

EVIDENCE_FILE = PROCESSED / "verified_event_evidence.csv"

QUEUE_FILE = PROCESSED / "injury_event_review_queue.csv"
TEMPLATE_FILE = PROCESSED / "verified_event_evidence_template.csv"
MASTER_FILE = PROCESSED / "verified_injury_master.csv"
REJECTED_FILE = PROCESSED / "evidence_rows_rejected.csv"
AUDIT_FILE = PROCESSED / "registry_build_audit.txt"

EVIDENCE_FIELDS = [
    "event_id",
    "gsis_id",
    "player_name",
    "season",
    "team",
    "diagnosis",
    "injury_date",
    "injury_game_id",
    "season_ending_status",
    "diagnosis_source_1_url",
    "diagnosis_source_2_url",
    "injury_date_game_source_url",
    "season_ending_source_1_url",
    "season_ending_source_2_url",
    "reviewer_notes",
]

SNAP_FIELDS = [
    "offensive_snaps",
    "defensive_snaps",
    "special_teams_snaps",
    "total_snaps",
]

POSTSEASON_TYPES = {"REG", "WC", "DIV", "CON", "SB"}


# ============================================================
# 2. GENERAL HELPERS
# ============================================================

def stop(message):
    raise SystemExit(f"\nERROR: {message}")


def read_csv(path):
    if not path.exists():
        stop(f"Required file does not exist: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=fields,
            extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(rows)


def clean(value):
    if value is None:
        return ""
    return str(value).strip()


def parse_date(value):
    value = clean(value)

    if not value:
        return None

    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def number(value):
    try:
        if value is None or clean(value) == "":
            return None
        return float(value)
    except (ValueError, TypeError):
        return None


def review_group_id(row):
    identity = clean(row.get("gsis_id"))

    if not identity:
        identity = clean(row.get("player_name")).lower()

    diagnosis = clean(row.get("candidate_diagnosis_text"))

    if not diagnosis:
        diagnosis = clean(row.get("injury_type"))

    key = "|".join([
        identity,
        clean(row.get("season")),
        clean(row.get("team")),
        diagnosis.lower(),
    ])

    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]

    return f"RG-{digest}"


def sum_snaps(rows, field):
    values = [
        number(row.get(field))
        for row in rows
    ]

    values = [value for value in values if value is not None]

    if not values:
        return ""

    return sum(values)


# ============================================================
# 3. LOAD INPUT DATA
# ============================================================

def load_data():

    print("\n[1/6] Loading project datasets...")

    candidates = read_csv(CANDIDATES_FILE)
    snaps = read_csv(SNAPS_FILE)
    schedule = read_csv(SCHEDULE_FILE)

    required_snap_fields = [
        "season",
        "game_type",
        "game_id",
        "gsis_id",
        "player_name",
        "team",
        *SNAP_FIELDS,
    ]

    for field in required_snap_fields:
        if field not in (snaps[0] if snaps else {}):
            stop(f"Snap history is missing column: {field}")

    required_schedule_fields = [
        "season",
        "game_id",
        "gameday",
        "home_team",
        "away_team",
    ]

    for field in required_schedule_fields:
        if field not in (schedule[0] if schedule else {}):
            stop(f"Schedule is missing column: {field}")

    print(f"Candidate observations: {len(candidates):,}")
    print(f"Player-game snap rows: {len(snaps):,}")
    print(f"Schedule rows: {len(schedule):,}")

    return candidates, snaps, schedule


# ============================================================
# 4. BUILD CANDIDATE REVIEW QUEUE
# ============================================================

def build_review_queue(candidates):

    print("\n[2/6] Building injury-event review queue...")

    queue = []

    for original in candidates:

        row = dict(original)

        row["review_group_id"] = review_group_id(row)

        row["research_review_status"] = "needs_independent_review"

        queue.append(row)

    fields = list(queue[0].keys()) if queue else [
        "review_group_id",
        "research_review_status",
    ]

    write_csv(QUEUE_FILE, queue, fields)

    print(f"Review queue rows: {len(queue):,}")

    return queue


# ============================================================
# 5. CREATE EVIDENCE TEMPLATE
# ============================================================

def create_evidence_template():

    print("\n[3/6] Checking evidence-entry template...")

    if not TEMPLATE_FILE.exists():

        write_csv(
            TEMPLATE_FILE,
            [],
            EVIDENCE_FIELDS
        )

        print(f"Created: {TEMPLATE_FILE}")

    else:
        print("Evidence template already exists.")

    if not EVIDENCE_FILE.exists():

        write_csv(
            EVIDENCE_FILE,
            [],
            EVIDENCE_FIELDS
        )

        print(f"Created working evidence file: {EVIDENCE_FILE}")
        print(
            "\nThe evidence file is currently empty. "
            "Add independently researched events before rebuilding the master."
        )

        return False

    return True


# ============================================================
# 6. PREPARE SCHEDULE LOOKUPS
# ============================================================

def prepare_schedule(schedule):

    by_game = defaultdict(list)
    by_season_game = {}

    for game in schedule:

        game_id = clean(game.get("game_id"))
        season = clean(game.get("season"))

        game_date = parse_date(game.get("gameday"))

        game["_parsed_date"] = game_date

        by_game[game_id].append(game)

        by_season_game[(season, game_id)] = game

    return by_game, by_season_game


# ============================================================
# 7. VALIDATE EVIDENCE ROWS
# ============================================================

def validate_evidence(evidence, schedule_by_game):

    print("\n[4/6] Validating evidence records...")

    accepted = []
    rejected = []

    required_fields = [
        "event_id",
        "gsis_id",
        "player_name",
        "season",
        "team",
        "diagnosis",
        "injury_date",
        "injury_game_id",
        "season_ending_status",
        "diagnosis_source_1_url",
        "diagnosis_source_2_url",
        "injury_date_game_source_url",
        "season_ending_source_1_url",
        "season_ending_source_2_url",
    ]

    for row in evidence:

        if not any(clean(value) for value in row.values()):
            continue

        reasons = []

        for field in required_fields:

            if not clean(row.get(field)):
                reasons.append(f"Missing {field}")

        try:
            season = int(clean(row.get("season")))
        except ValueError:
            season = None

        if season is None or not START_SEASON <= season <= END_SEASON:
            reasons.append("Season outside 2013-2025 scope")

        if clean(row.get("season_ending_status")) != "verified_season_ending":
            reasons.append("Season-ending status not verified")

        injury_date = parse_date(row.get("injury_date"))

        if injury_date is None:
            reasons.append("Invalid injury date")

        game_id = clean(row.get("injury_game_id"))

        matching_games = [
            game
            for game in schedule_by_game.get(game_id, [])
            if clean(game.get("season")) == clean(row.get("season"))
        ]

        if len(matching_games) != 1:

            reasons.append(
                "Injury game does not uniquely match schedule"
            )

        else:

            game = matching_games[0]

            team = clean(row.get("team"))

            if team not in [
                clean(game.get("home_team")),
                clean(game.get("away_team")),
            ]:
                reasons.append("Team does not match injury game")

            game_date = game.get("_parsed_date")

            if injury_date and game_date and injury_date != game_date:
                reasons.append("Injury date does not match schedule date")

        if reasons:

            rejected_row = dict(row)
            rejected_row["rejection_reasons"] = "; ".join(reasons)

            rejected.append(rejected_row)

        else:

            accepted_row = dict(row)

            accepted_row["season"] = season
            accepted_row["injury_date"] = injury_date.isoformat()

            accepted.append(accepted_row)

    print(f"Evidence rows accepted: {len(accepted)}")
    print(f"Evidence rows rejected: {len(rejected)}")

    return accepted, rejected


# ============================================================
# 8. LINK SNAP WORKLOAD AND RETURN
# ============================================================

def link_workload(events, snaps, schedule_by_season_game):

    print("\n[5/6] Linking player snap workload...")

    snap_rows = []

    for original in snaps:

        row = dict(original)

        key = (
            clean(row.get("season")),
            clean(row.get("game_id")),
        )

        game = schedule_by_season_game.get(key)

        row["_game_date"] = (
            game.get("_parsed_date") if game else None
        )

        snap_rows.append(row)

    master = []

    for event in events:

        injury_date = parse_date(event["injury_date"])

        player_snaps = [
            row
            for row in snap_rows
            if clean(row.get("gsis_id")) == clean(event["gsis_id"])
        ]

        # Pre-injury workload is regular-season only.
        # The injury game is deliberately excluded.
        pre_injury = [
            row
            for row in player_snaps
            if clean(row.get("game_type")) == "REG"
            and row.get("_game_date") is not None
            and row["_game_date"] < injury_date
            and clean(row.get("season")) == str(event["season"])
            and clean(row.get("team")) == clean(event["team"])
            and clean(row.get("game_id")) != clean(event["injury_game_id"])
        ]

        pre_injury.sort(
            key=lambda row: (
                row["_game_date"],
                clean(row.get("week")),
            )
        )

        last_3 = pre_injury[-3:]
        last_5 = pre_injury[-5:]

        # First subsequent regular/postseason appearance with >=1 snap.
        later_games = [
            row
            for row in player_snaps
            if clean(row.get("game_type")) in POSTSEASON_TYPES
            and row.get("_game_date") is not None
            and row["_game_date"] > injury_date
            and number(row.get("total_snaps")) is not None
            and number(row.get("total_snaps")) > 0
        ]

        later_games.sort(
            key=lambda row: (
                row["_game_date"],
                clean(row.get("game_id")),
            )
        )

        first_return = later_games[0] if later_games else None

        output = dict(event)

        for field in SNAP_FIELDS:

            output[f"pre_injury_{field}"] = sum_snaps(
                pre_injury,
                field
            )

            output[f"last_3_{field}"] = sum_snaps(
                last_3,
                field
            )

            output[f"last_5_{field}"] = sum_snaps(
                last_5,
                field
            )

        output["pre_injury_games_with_snap_data"] = len(pre_injury)

        output["pre_injury_snap_data_available"] = (
            "True" if pre_injury else "False"
        )

        output["first_subsequent_game_id"] = (
            clean(first_return.get("game_id"))
            if first_return else ""
        )

        output["first_subsequent_game_date"] = (
            first_return["_game_date"].isoformat()
            if first_return else ""
        )

        output["first_subsequent_game_type"] = (
            clean(first_return.get("game_type"))
            if first_return else ""
        )

        output["first_subsequent_team"] = (
            clean(first_return.get("team"))
            if first_return else ""
        )

        output["first_subsequent_total_snaps"] = (
            clean(first_return.get("total_snaps"))
            if first_return else ""
        )

        output["injury_game_snaps_excluded"] = "True"

        output["return_measure_definition"] = (
            "First subsequent REG/postseason game with at least "
            "one recorded snap; not medical clearance or full recovery."
        )

        master.append(output)

    return master


# ============================================================
# 9. MAIN EXECUTION
# ============================================================

def main():

    PROCESSED.mkdir(parents=True, exist_ok=True)

    candidates, snaps, schedule = load_data()

    queue = build_review_queue(candidates)

    evidence_exists = create_evidence_template()

    schedule_by_game, schedule_by_season_game = prepare_schedule(schedule)

    if not evidence_exists:

        write_csv(
            MASTER_FILE,
            [],
            EVIDENCE_FIELDS
        )

        write_csv(
            REJECTED_FILE,
            [],
            EVIDENCE_FIELDS + ["rejection_reasons"]
        )

        audit = [
            "GRIDIRONHEALTH REGISTRY BUILD AUDIT",
            f"Research scope: {START_SEASON}-{END_SEASON}",
            f"Candidate observations: {len(candidates)}",
            f"Review queue rows: {len(queue)}",
            f"Snap-history rows: {len(snaps)}",
            f"Schedule rows: {len(schedule)}",
            "Evidence file was newly created and is empty.",
            "No events admitted to the verified master.",
            "Enter independently researched evidence and rerun.",
        ]

        AUDIT_FILE.write_text(
            "\n".join(audit),
            encoding="utf-8"
        )

        print("\n".join(audit))
        return

    evidence = read_csv(EVIDENCE_FILE)

    accepted, rejected = validate_evidence(
        evidence,
        schedule_by_game
    )

    master = link_workload(
        accepted,
        snaps,
        schedule_by_season_game
    )

    master_fields = list(EVIDENCE_FIELDS)

    if master:
        for field in master[0]:
            if field not in master_fields:
                master_fields.append(field)

    write_csv(
        MASTER_FILE,
        master,
        master_fields
    )

    rejected_fields = EVIDENCE_FIELDS + ["rejection_reasons"]

    write_csv(
        REJECTED_FILE,
        rejected,
        rejected_fields
    )

    audit = [
        "GRIDIRONHEALTH REGISTRY BUILD AUDIT",
        f"Research scope: NFL seasons {START_SEASON}-{END_SEASON}",
        f"Candidate observations: {len(candidates)}",
        f"Review queue rows: {len(queue)}",
        f"Snap-history rows: {len(snaps)}",
        f"Schedule rows: {len(schedule)}",
        f"Evidence rows admitted: {len(master)}",
        f"Evidence rows rejected: {len(rejected)}",
        "Source URLs are not automatically authenticated.",
        "Season-ending status requires independent researcher verification.",
        "Injury-game snaps excluded from pre-injury workload.",
        "Return means first subsequent REG/postseason game with >=1 snap.",
    ]

    AUDIT_FILE.write_text(
        "\n".join(audit),
        encoding="utf-8"
    )

    print("\n".join(audit))

    print("\nOUTPUT FILES")
    print(f"Review queue: {QUEUE_FILE}")
    print(f"Evidence template: {TEMPLATE_FILE}")
    print(f"Verified master: {MASTER_FILE}")
    print(f"Rejected evidence: {REJECTED_FILE}")
    print(f"Audit: {AUDIT_FILE}")


if __name__ == "__main__":
    main()
