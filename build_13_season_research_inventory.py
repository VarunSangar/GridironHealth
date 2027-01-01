
"""
GRIDIRONHEALTH
Integrated 13-season injury research inventory and exposure pipeline.

Scope: NFL seasons 2013-2025 inclusive.

IMPORTANT RESEARCH DEFINITIONS
------------------------------
1. Candidate report observations are not automatically unique injuries.
2. Weekly injury reports do not independently establish season-ending status.
3. Only manually documented evidence rows meeting validation rules enter
   the verified injury master.
4. Injury-game snaps are excluded from pre-injury workload.
5. Missing snap data is never converted into zero.
6. Return-to-action means first subsequent REG/postseason game with
   at least one recorded snap. It is not medical clearance or recovery.
7. The comparison cohort is a matched observational comparison set.
   Absence of a verified injury record does not prove a player was healthy.

Run from the GridironHealth repository root:
    python build_13_season_research_inventory.py
"""

from pathlib import Path
from collections import defaultdict, Counter
from datetime import datetime
import csv
import hashlib
import json


# ============================================================
# 1. CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "processed"

START_SEASON = 2013
END_SEASON = 2025

CANDIDATE_FILE = DATA / "injury_candidate_ledger_2013_2025.csv"
SNAP_FILE = DATA / "player_game_snap_history_2013_2025.csv"
SCHEDULE_FILE = DATA / "schedule_2013_2025.csv"
EVIDENCE_FILE = DATA / "verified_event_evidence.csv"

INVENTORY_OUT = DATA / "injury_research_inventory.csv"
EXPOSURE_OUT = DATA / "player_game_exposure_panel.csv"
MASTER_OUT = DATA / "verified_injury_master.csv"
COMPARISON_OUT = DATA / "matched_comparison_cohort.csv"
CATEGORY_OUT = DATA / "injury_category_summary.csv"
SEASON_OUT = DATA / "season_summary.csv"
AUDIT_OUT = DATA / "research_quality_audit.txt"

POSTSEASON_TYPES = {"REG", "WC", "DIV", "CON", "SB"}

SNAP_FIELDS = [
    "offensive_snaps",
    "defensive_snaps",
    "special_teams_snaps",
    "total_snaps",
]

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

REQUIRED_EVIDENCE = [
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


# ============================================================
# 2. CSV AND VALUE HELPERS
# ============================================================

def read_csv(path):
    if not path.exists():
        raise FileNotFoundError(f"Required file missing: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields=None):
    if fields is None:
        fields = list(rows[0].keys()) if rows else []

    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fields,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)


def clean(value):
    return "" if value is None else str(value).strip()


def parse_int(value):
    try:
        return int(float(clean(value)))
    except (ValueError, TypeError):
        return None


def parse_number(value):
    try:
        text = clean(value)
        return float(text) if text else None
    except (ValueError, TypeError):
        return None


def parse_date(value):
    text = clean(value)
    if not text:
        return None

    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def sum_known(rows, field):
    values = [
        parse_number(row.get(field))
        for row in rows
    ]
    values = [x for x in values if x is not None]

    # No observations means unknown, not zero.
    return round(sum(values), 2) if values else ""


def mean_known(rows, field):
    values = [
        parse_number(row.get(field))
        for row in rows
    ]
    values = [x for x in values if x is not None]

    return round(sum(values) / len(values), 2) if values else ""


def stable_id(prefix, parts):
    raw = "|".join(clean(x) for x in parts)
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:14]
    return f"{prefix}-{digest}"


def require_columns(rows, required, label):
    if not rows:
        raise ValueError(f"{label} is empty.")

    missing = [c for c in required if c not in rows[0]]

    if missing:
        raise ValueError(
            f"{label} is missing required columns: {missing}"
        )


# ============================================================
# 3. LOAD AND VALIDATE SOURCE DATA
# ============================================================

def load_sources():
    print("\n[1/8] Loading source datasets...")

    candidates = read_csv(CANDIDATE_FILE)
    snaps = read_csv(SNAP_FILE)
    schedule = read_csv(SCHEDULE_FILE)

    require_columns(
        candidates,
        [
            "candidate_row_id",
            "season",
            "team",
            "week",
            "gsis_id",
            "position",
            "full_name",
            "candidate_diagnosis_text",
            "diagnosis_category",
            "verification_status",
        ],
        "Candidate ledger",
    )

    require_columns(
        snaps,
        [
            "season",
            "game_type",
            "week",
            "game_id",
            "gsis_id",
            "player_name",
            "position",
            "team",
            *SNAP_FIELDS,
        ],
        "Snap history",
    )

    require_columns(
        schedule,
        [
            "game_id",
            "season",
            "game_type",
            "week",
            "gameday",
            "away_team",
            "home_team",
        ],
        "Schedule",
    )

    if EVIDENCE_FILE.exists():
        evidence = read_csv(EVIDENCE_FILE)
    else:
        evidence = []
        write_csv(EVIDENCE_FILE, [], EVIDENCE_FIELDS)

    print(f"Candidate observations: {len(candidates):,}")
    print(f"Player-game snap rows: {len(snaps):,}")
    print(f"Schedule rows: {len(schedule):,}")
    print(f"Evidence rows: {len(evidence):,}")

    return candidates, snaps, schedule, evidence


# ============================================================
# 4. BUILD SCHEDULE INDEX
# ============================================================

def build_schedule_index(schedule):
    by_game = defaultdict(list)
    by_season_game = {}

    for original in schedule:
        row = dict(original)
        row["_date"] = parse_date(row.get("gameday"))

        game_id = clean(row.get("game_id"))
        season = clean(row.get("season"))

        by_game[game_id].append(row)
        by_season_game[(season, game_id)] = row

    return by_game, by_season_game


# ============================================================
# 5. BUILD LIVING CANDIDATE INVENTORY
# ============================================================

def build_inventory(candidates):
    print("\n[2/8] Building 13-season candidate inventory...")

    inventory = []
    seen_candidate_ids = set()

    for original in candidates:
        row = dict(original)

        season = parse_int(row.get("season"))

        row["inventory_scope_status"] = (
            "in_scope"
            if season is not None
            and START_SEASON <= season <= END_SEASON
            else "out_of_scope"
        )

        row["review_group_id"] = stable_id(
            "RG",
            [
                row.get("gsis_id"),
                row.get("season"),
                row.get("team"),
                row.get("candidate_diagnosis_text"),
            ],
        )

        candidate_id = clean(row.get("candidate_row_id"))

        if candidate_id in seen_candidate_ids:
            row["inventory_quality_flag"] = "duplicate_candidate_row_id"
        else:
            row["inventory_quality_flag"] = ""
            seen_candidate_ids.add(candidate_id)

        row["research_interpretation"] = (
            "Candidate report observation; not automatically a unique injury event."
        )

        row["independent_event_verification_required"] = "True"

        inventory.append(row)

    write_csv(INVENTORY_OUT, inventory)

    in_scope = sum(
        row["inventory_scope_status"] == "in_scope"
        for row in inventory
    )

    print(f"Inventory observations: {len(inventory):,}")
    print(f"In-scope observations: {in_scope:,}")

    return inventory


# ============================================================
# 6. BUILD PLAYER-GAME EXPOSURE PANEL
# ============================================================

def build_exposure_panel(snaps, schedule_by_season_game):
    print("\n[3/8] Calculating player-game workload metrics...")

    # Attach schedule date and opponent to every snap row.
    grouped = defaultdict(list)
    unmatched_schedule = 0

    for original in snaps:
        row = dict(original)

        key = (
            clean(row.get("season")),
            clean(row.get("game_id")),
        )

        game = schedule_by_season_game.get(key)

        if game is None:
            unmatched_schedule += 1
            row["_date"] = None
            row["_opponent"] = ""
        else:
            row["_date"] = game.get("_date")

            team = clean(row.get("team"))

            if team == clean(game.get("home_team")):
                row["_opponent"] = clean(game.get("away_team"))
            elif team == clean(game.get("away_team")):
                row["_opponent"] = clean(game.get("home_team"))
            else:
                row["_opponent"] = ""

        # Workload histories are grouped by player and season.
        grouped[
            (
                clean(row.get("gsis_id")),
                clean(row.get("season")),
            )
        ].append(row)

    panel = []

    for (gsis_id, season), player_rows in grouped.items():

        player_rows.sort(
            key=lambda r: (
                r.get("_date") or parse_date("1900-01-01"),
                clean(r.get("game_id")),
            )
        )

        previous_regular_games = []

        for row in player_rows:

            current_date = row.get("_date")
            game_type = clean(row.get("game_type"))

            # Prior regular-season exposure only.
            prior = list(previous_regular_games)

            last_3 = prior[-3:]
            last_5 = prior[-5:]

            output = dict(row)

            output.pop("_date", None)

            output["opponent"] = row.get("_opponent", "")
            output.pop("_opponent", None)

            output["prior_regular_season_games_with_snap_record"] = len(prior)

            output["prior_3_games_available"] = len(last_3)
            output["prior_5_games_available"] = len(last_5)

            output["days_since_previous_regular_game"] = ""

            if prior and current_date:
                previous_date = prior[-1].get("_date")

                if previous_date:
                    output["days_since_previous_regular_game"] = (
                        current_date - previous_date
                    ).days

            for field in SNAP_FIELDS:

                output[f"previous_game_{field}"] = (
                    prior[-1].get(field, "")
                    if prior else ""
                )

                output[f"previous_3_games_{field}"] = sum_known(
                    last_3,
                    field,
                )

                output[f"previous_5_games_{field}"] = sum_known(
                    last_5,
                    field,
                )

                output[f"season_to_date_{field}"] = sum_known(
                    prior,
                    field,
                )

                output[f"average_prior_game_{field}"] = mean_known(
                    prior,
                    field,
                )

            output["prior_regular_game_snap_records"] = len(prior)

            output["workload_missingness_flag"] = (
                "no_prior_regular_game_records"
                if not prior
                else ""
            )

            output["exposure_definition"] = (
                "Prior regular-season games in the same season; "
                "current game excluded."
            )

            panel.append(output)

            # Only regular-season games enter the next game's workload.
            # Current game snaps are added AFTER calculating its exposure.
            if game_type == "REG" and current_date is not None:
                previous_regular_games.append(row)

    write_csv(EXPOSURE_OUT, panel)

    print(f"Exposure panel rows: {len(panel):,}")
    print(f"Schedule-unmatched snap rows: {unmatched_schedule:,}")

    return panel, unmatched_schedule


# ============================================================
# 7. VERIFY MANUALLY DOCUMENTED EVENTS
# ============================================================

def validate_evidence(evidence, schedule_by_game):
    print("\n[4/8] Validating independently researched events...")

    accepted = []
    rejected = []
    seen_event_ids = set()

    for original in evidence:
        row = dict(original)

        if not any(clean(v) for v in row.values()):
            continue

        reasons = []

        for field in REQUIRED_EVIDENCE:
            if not clean(row.get(field)):
                reasons.append(f"missing_{field}")

        event_id = clean(row.get("event_id"))

        if event_id in seen_event_ids:
            reasons.append("duplicate_event_id")

        seen_event_ids.add(event_id)

        season = parse_int(row.get("season"))

        if season is None or not START_SEASON <= season <= END_SEASON:
            reasons.append("season_outside_research_scope")

        if clean(row.get("season_ending_status")) != "verified_season_ending":
            reasons.append("season_ending_status_not_verified")

        injury_date = parse_date(row.get("injury_date"))

        if injury_date is None:
            reasons.append("invalid_injury_date")

        game_id = clean(row.get("injury_game_id"))

        matching_games = [
            game
            for game in schedule_by_game.get(game_id, [])
            if clean(game.get("season")) == clean(row.get("season"))
        ]

        if len(matching_games) != 1:
            reasons.append("injury_game_not_unique_in_schedule")
        else:
            game = matching_games[0]

            team = clean(row.get("team"))

            if team not in [
                clean(game.get("home_team")),
                clean(game.get("away_team")),
            ]:
                reasons.append("event_team_not_in_game")

            if injury_date and game.get("_date"):
                if injury_date != game["_date"]:
                    reasons.append("injury_date_differs_from_game_date")

        if reasons:
            row["rejection_reasons"] = ";".join(reasons)
            rejected.append(row)
        else:
            row["season"] = season
            row["injury_date"] = injury_date.isoformat()
            accepted.append(row)

    print(f"Evidence rows accepted: {len(accepted):,}")
    print(f"Evidence rows requiring correction: {len(rejected):,}")

    return accepted, rejected


# ============================================================
# 8. LINK VERIFIED EVENTS TO EXPOSURE AND RETURN
# ============================================================

def build_verified_master(
    events,
    panel,
    schedule_by_season_game,
):
    print("\n[5/8] Building verified event master...")

    panel_index = defaultdict(list)

    for row in panel:
        key = (
            clean(row.get("gsis_id")),
            clean(row.get("season")),
            clean(row.get("game_id")),
        )
        panel_index[key].append(row)

    # Rebuild date-bearing snap rows for subsequent-game identification.
    master = []

    for event in events:

        injury_date = parse_date(event["injury_date"])

        injury_key = (
            clean(event.get("gsis_id")),
            str(event.get("season")),
            clean(event.get("injury_game_id")),
        )

        injury_game_rows = panel_index.get(injury_key, [])

        if not injury_game_rows:
            # Event evidence may be valid even if the player has no snap
            # record in the injury game. Preserve it and flag the limitation.
            injury_snap = None
        else:
            injury_snap = injury_game_rows[0]

        # Find all subsequent player snap records in REG/postseason.
        later = []

        for row in panel:
            if clean(row.get("gsis_id")) != clean(event.get("gsis_id")):
                continue

            if clean(row.get("game_type")) not in POSTSEASON_TYPES:
                continue

            key = (
                clean(row.get("season")),
                clean(row.get("game_id")),
            )

            game = schedule_by_season_game.get(key)

            if game is None or game.get("_date") is None:
                continue

            if game["_date"] <= injury_date:
                continue

            total = parse_number(row.get("total_snaps"))

            if total is None or total <= 0:
                continue

            later.append((game["_date"], row))

        later.sort(key=lambda item: item[0])

        first_return = later[0][1] if later else None
        return_date = later[0][0] if later else None

        output = dict(event)

        output["injury_game_snap_record_available"] = (
            "True" if injury_snap else "False"
        )

        if injury_snap:
            for field in SNAP_FIELDS:
                output[f"injury_game_{field}"] = injury_snap.get(field, "")
        else:
            for field in SNAP_FIELDS:
                output[f"injury_game_{field}"] = ""

        output["first_subsequent_game_id"] = (
            first_return.get("game_id", "") if first_return else ""
        )

        output["first_subsequent_game_date"] = (
            return_date.isoformat() if return_date else ""
        )

        output["days_to_first_subsequent_game"] = (
            (return_date - injury_date).days
            if return_date else ""
        )

        output["first_subsequent_game_type"] = (
            first_return.get("game_type", "") if first_return else ""
        )

        output["first_subsequent_team"] = (
            first_return.get("team", "") if first_return else ""
        )

        output["first_subsequent_offensive_snaps"] = (
            first_return.get("offensive_snaps", "") if first_return else ""
        )

        output["first_subsequent_defensive_snaps"] = (
            first_return.get("defensive_snaps", "") if first_return else ""
        )

        output["first_subsequent_special_teams_snaps"] = (
            first_return.get("special_teams_snaps", "") if first_return else ""
        )

        output["first_subsequent_total_snaps"] = (
            first_return.get("total_snaps", "") if first_return else ""
        )

        output["return_measure_definition"] = (
            "First subsequent REG/postseason game with at least one "
            "recorded snap; not medical clearance or full recovery."
        )

        # Exposure before the injury game is retrieved from the panel row
        # for that player and game, where the current game was excluded.
        if injury_snap:
            for key, value in injury_snap.items():
                if (
                    key.startswith("previous_game_")
                    or key.startswith("previous_3_games_")
                    or key.startswith("previous_5_games_")
                    or key.startswith("season_to_date_")
                    or key.startswith("average_prior_game_")
                    or key in [
                        "prior_regular_season_games_with_snap_record",
                        "days_since_previous_regular_game",
                        "prior_3_games_available",
                        "prior_5_games_available",
                        "workload_missingness_flag",
                    ]
                ):
                    output[key] = value

        master.append(output)

    write_csv(MASTER_OUT, master)

    print(f"Verified events in master: {len(master):,}")

    return master


# ============================================================
# 9. BUILD MATCHED PLAYER-GAME COMPARISON COHORT
# ============================================================

def build_comparison_cohort(master, panel):
    print("\n[6/8] Building matched comparison observations...")

    verified_keys = {
        (
            clean(event.get("gsis_id")),
            str(event.get("season")),
            clean(event.get("injury_game_id")),
        )
        for event in master
    }

    # Match strata: season, week, game type, and position.
    verified_strata = set()

    for event in master:
        verified_strata.add(
            (
                str(event.get("season")),
                clean(event.get("week")),
                clean(event.get("game_type")),
                clean(event.get("position")),
            )
        )

    comparisons = []

    for row in panel:

        stratum = (
            clean(row.get("season")),
            clean(row.get("week")),
            clean(row.get("game_type")),
            clean(row.get("position")),
        )

        if stratum not in verified_strata:
            continue

        key = (
            clean(row.get("gsis_id")),
            clean(row.get("season")),
            clean(row.get("game_id")),
        )

        is_case = key in verified_keys

        output = dict(row)

        output["matched_stratum"] = "|".join(stratum)

        output["verified_injury_event_in_this_game"] = (
            "True" if is_case else "False"
        )

        output["comparison_interpretation"] = (
            "Verified injury event"
            if is_case
            else "No verified event linked to this player-game in current registry"
        )

        comparisons.append(output)

    write_csv(COMPARISON_OUT, comparisons)

    print(f"Matched comparison observations: {len(comparisons):,}")

    return comparisons


# ============================================================
# 10. DESCRIPTIVE SUMMARIES
# ============================================================

def build_summaries(master, inventory):

    print("\n[7/8] Building descriptive summaries...")

    category_groups = defaultdict(list)
    season_groups = defaultdict(list)

    for event in master:
        category = clean(event.get("diagnosis")) or "Unspecified diagnosis"
        season = clean(event.get("season"))

        category_groups[category].append(event)
        season_groups[season].append(event)

    category_rows = []

    for category, rows in sorted(category_groups.items()):

        category_rows.append({
            "diagnosis": category,
            "verified_event_count": len(rows),
            "unique_players": len({
                clean(r.get("gsis_id")) for r in rows
            }),
            "events_with_return_record": sum(
                bool(clean(r.get("first_subsequent_game_id")))
                for r in rows
            ),
            "mean_days_to_first_subsequent_game": mean_known(
                rows,
                "days_to_first_subsequent_game",
            ),
        })

    write_csv(
        CATEGORY_OUT,
        category_rows,
        [
            "diagnosis",
            "verified_event_count",
            "unique_players",
            "events_with_return_record",
            "mean_days_to_first_subsequent_game",
        ],
    )

    season_rows = []

    for season in range(START_SEASON, END_SEASON + 1):

        candidates = [
            row for row in inventory
            if parse_int(row.get("season")) == season
        ]

        events = season_groups.get(str(season), [])

        season_rows.append({
            "season": season,
            "candidate_report_observations": len(candidates),
            "verified_injury_events": len(events),
            "unique_verified_players": len({
                clean(r.get("gsis_id")) for r in events
            }),
            "events_with_return_record": sum(
                bool(clean(r.get("first_subsequent_game_id")))
                for r in events
            ),
        })

    write_csv(
        SEASON_OUT,
        season_rows,
        [
            "season",
            "candidate_report_observations",
            "verified_injury_events",
            "unique_verified_players",
            "events_with_return_record",
        ],
    )

    return category_rows, season_rows


# ============================================================
# 11. QUALITY AUDIT
# ============================================================

def write_audit(
    candidates,
    snaps,
    schedule,
    evidence,
    inventory,
    panel,
    master,
    rejected,
    unmatched_schedule,
    comparisons,
):

    print("\n[8/8] Writing research quality audit...")

    candidate_ids = [
        clean(row.get("candidate_row_id"))
        for row in candidates
    ]

    duplicate_candidate_ids = (
        len(candidate_ids) - len(set(candidate_ids))
    )

    event_ids = [
        clean(row.get("event_id"))
        for row in master
    ]

    duplicate_verified_event_ids = (
        len(event_ids) - len(set(event_ids))
    )

    seasons_present = sorted({
        parse_int(row.get("season"))
        for row in candidates
        if parse_int(row.get("season")) is not None
    })

    audit = [
        "GRIDIRONHEALTH 13-SEASON RESEARCH INVENTORY AUDIT",
        "=" * 55,
        f"Research scope: {START_SEASON}-{END_SEASON}",
        "",
        "SOURCE DATA",
        f"Candidate observations: {len(candidates):,}",
        f"Snap-history rows: {len(snaps):,}",
        f"Schedule rows: {len(schedule):,}",
        f"Evidence rows supplied: {len(evidence):,}",
        "",
        "INVENTORY",
        f"Inventory rows: {len(inventory):,}",
        f"Seasons represented in candidates: {seasons_present}",
        f"Duplicate candidate IDs: {duplicate_candidate_ids:,}",
        "",
        "EXPOSURE PANEL",
        f"Player-game panel rows: {len(panel):,}",
        f"Snap rows without schedule match: {unmatched_schedule:,}",
        "Exposure windows use prior REG games only.",
        "Current game excluded from pre-game workload.",
        "Missing values are not converted to zero.",
        "",
        "EVENT VERIFICATION",
        f"Verified master events: {len(master):,}",
        f"Rejected evidence rows: {len(rejected):,}",
        f"Duplicate verified event IDs: {duplicate_verified_event_ids:,}",
        "",
        "COMPARISON COHORT",
        f"Matched player-game observations: {len(comparisons):,}",
        "Matching dimensions: season, week, game type, position.",
        "Non-case observations are not proven healthy controls.",
        "",
        "LIMITATIONS",
        "Candidate report rows are not unique injury events.",
        "Source URLs are not automatically authenticated.",
        "Season-ending status requires independent evidence review.",
        "Return-to-action is a participation measure, not medical recovery.",
        "The comparison cohort may contain unreported or unverified injuries.",
        "Descriptive associations do not establish causation.",
    ]

    AUDIT_OUT.write_text(
        "\n".join(audit),
        encoding="utf-8",
    )

    print("\n".join(audit))


# ============================================================
# 12. MAIN
# ============================================================

def main():

    DATA.mkdir(parents=True, exist_ok=True)

    (
        candidates,
        snaps,
        schedule,
        evidence,
    ) = load_sources()

    schedule_by_game, schedule_by_season_game = (
        build_schedule_index(schedule)
    )

    inventory = build_inventory(candidates)

    panel, unmatched_schedule = build_exposure_panel(
        snaps,
        schedule_by_season_game,
    )

    accepted, rejected = validate_evidence(
        evidence,
        schedule_by_game,
    )

    rejected_fields = EVIDENCE_FIELDS + ["rejection_reasons"]

    write_csv(
        DATA / "evidence_rows_rejected.csv",
        rejected,
        rejected_fields,
    )

    master = build_verified_master(
        accepted,
        panel,
        schedule_by_season_game,
    )

    comparisons = build_comparison_cohort(
        master,
        panel,
    )

    build_summaries(
        master,
        inventory,
    )

    write_audit(
        candidates,
        snaps,
        schedule,
        evidence,
        inventory,
        panel,
        master,
        rejected,
        unmatched_schedule,
        comparisons,
    )

    print("\n" + "=" * 55)
    print("GRIDIRONHEALTH PIPELINE COMPLETE")
    print("=" * 55)

    for path in [
        INVENTORY_OUT,
        EXPOSURE_OUT,
        MASTER_OUT,
        COMPARISON_OUT,
        CATEGORY_OUT,
        SEASON_OUT,
        AUDIT_OUT,
        DATA / "evidence_rows_rejected.csv",
    ]:
        print(f"Created: {path}")


if __name__ == "__main__":
    main()
