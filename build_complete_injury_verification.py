
from pathlib import Path
from collections import defaultdict
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus
from datetime import datetime
import csv
import hashlib
import re
import json
import time

# ================================================================
# GRIDIRONHEALTH
# HISTORICAL EVENT DISCOVERY, SOURCE EVIDENCE, VERIFICATION,
# EXPOSURE LINKAGE AND COMPARISON OBSERVATIONS
#
# Research seasons: 2013-2025
#
# IMPORTANT:
# - Automated discovery is not medical verification.
# - Search links are leads, not evidence.
# - URLs are not authenticated merely by existing.
# - Human review of actual source content is required.
# - Unresolved cases never enter the verified master.
# ================================================================

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "processed"
RAW = ROOT / "data" / "raw"

START_SEASON = 2013
END_SEASON = 2025

USER_AGENT = (
    "GridironHealthResearch/1.0 "
    "(historical academic research; contact: project documentation)"
)

# ------------------------------------------------
# INPUT FILES
# ------------------------------------------------

INPUT = {
    "inventory": DATA / "injury_research_inventory.csv",
    "exposure": DATA / "player_game_exposure_panel.csv",
    "schedule": DATA / "schedule_2013_2025.csv",
    "external": DATA / "external_event_candidates.csv",
    "event_claims": DATA / "event_adjudication.csv",
    "evidence": DATA / "injury_event_source_evidence.csv",
}

# ------------------------------------------------
# OUTPUT FILES
# ------------------------------------------------

OUTPUT = {
    "discovery": DATA / "injury_event_discovery_register.csv",
    "source_catalog": DATA / "trusted_source_catalog.csv",
    "source_errors": DATA / "source_download_audit.csv",
    "verified": DATA / "verified_injury_exposure_master.csv",
    "unresolved": DATA / "unresolved_injury_events.csv",
    "excluded": DATA / "excluded_injury_events.csv",
    "rejected_evidence": DATA / "rejected_source_evidence.csv",
    "comparison": DATA / "risk_set_comparison_candidates.csv",
    "audit": DATA / "complete_verification_audit.txt",
}

# ------------------------------------------------
# SOURCE CATALOG
#
# These are actual provider/documentation endpoints.
# nflverse datasets are DISCOVERY / CROSS-CHECK sources.
# They are not treated as medical diagnosis verification.
# ------------------------------------------------

SOURCE_CATALOG = [
    {
        "source_id": "NFLVERSE_INJURY_REPORTS",
        "publisher": "nflverse",
        "source_type": "structured_injury_reports",
        "url": (
            "https://github.com/nflverse/nflverse-data/releases/"
            "download/injuries/injuries_{season}.csv"
        ),
        "coverage": "2009 onward",
        "research_role": "candidate_discovery",
        "verification_authority": "not_sufficient_alone",
        "documentation": (
            "https://nflreadr.nflverse.com/reference/load_injuries.html"
        ),
    },
    {
        "source_id": "NFLVERSE_TRANSACTIONS",
        "publisher": "nflverse",
        "source_type": "structured_player_transactions",
        "url": (
            "https://github.com/nflverse/nflverse-data/releases/"
            "download/transactions/transactions_{season}.csv"
        ),
        "coverage": "1990 onward",
        "research_role": "roster_transaction_discovery",
        "verification_authority": "not_sufficient_alone",
        "documentation": (
            "https://nflreadr.nflverse.com/reference/load_transactions.html"
        ),
    },
    {
        "source_id": "NFLVERSE_DATA_DICTIONARY",
        "publisher": "nflverse",
        "source_type": "data_documentation",
        "url": "https://nflverse.com/dictionary/",
        "coverage": "dataset documentation",
        "research_role": "schema_and_provenance",
        "verification_authority": "not_event_evidence",
        "documentation": "https://nflverse.com/data.html",
    },
    {
        "source_id": "NFL_OFFICIAL_NEWS",
        "publisher": "NFL.com",
        "source_type": "official_league_reporting",
        "url": "https://www.nfl.com/news/",
        "coverage": "historical reporting archive",
        "research_role": "event_verification_lead",
        "verification_authority": "review_article_content",
        "documentation": "https://www.nfl.com/news/",
    },
    {
        "source_id": "AP_NEWS",
        "publisher": "Associated Press",
        "source_type": "independent_news_reporting",
        "url": "https://apnews.com/hub/nfl",
        "coverage": "historical reporting archive",
        "research_role": "independent_corroboration",
        "verification_authority": "review_article_content",
        "documentation": "https://apnews.com/hub/nfl",
    },
    {
        "source_id": "REUTERS_SPORTS",
        "publisher": "Reuters",
        "source_type": "independent_news_reporting",
        "url": "https://www.reuters.com/world/us/",
        "coverage": "historical reporting archive",
        "research_role": "independent_corroboration",
        "verification_authority": "review_article_content",
        "documentation": "https://www.reuters.com/",
    },
    {
        "source_id": "ESPN_NFL",
        "publisher": "ESPN",
        "source_type": "independent_sports_reporting",
        "url": "https://www.espn.com/nfl/",
        "coverage": "historical reporting archive",
        "research_role": "independent_corroboration",
        "verification_authority": "review_article_content",
        "documentation": "https://www.espn.com/nfl/",
    },
]

# ------------------------------------------------
# EVENT TAXONOMY
# ------------------------------------------------

ELIGIBLE_CATEGORIES = {
    "muscle",
    "tendon",
    "ligament",
    "cartilage",
    "other_soft_tissue",
}

VALID_CONTEXTS = {
    "game",
    "practice",
    "preseason",
    "other",
}

POSTSEASON_TYPES = {
    "wc", "wildcard", "wild_card",
    "div", "divisional",
    "conf", "conference",
    "sb", "super_bowl",
}

REGULAR_TYPES = {"reg", "regular", "regular_season"}

# ------------------------------------------------
# INPUT SCHEMAS
# ------------------------------------------------

EVENT_CLAIM_FIELDS = [
    "event_id",
    "gsis_id",
    "player_name",
    "position",
    "season",
    "team",
    "game_type",
    "week",
    "event_context",
    "diagnosis",
    "injury_category",
    "anatomical_location",
    "injury_subtype",
    "injury_date",
    "injury_game_id",
    "season_ending_status",
    "event_disposition",
    "reviewer",
    "review_date",
    "review_notes",
]

EVIDENCE_FIELDS = [
    "source_id",
    "event_id",
    "source_url",
    "source_publisher",
    "source_type",
    "source_publication_date",
    "claim_diagnosis",
    "claim_injury_date",
    "claim_injury_game",
    "claim_season_ending",
    "claim_anatomy",
    "claim_subtype",
    "claim_event_context",
    "claim_excerpt",
    "reviewed_full_text",
    "independent_source",
    "official_primary_source",
    "review_status",
    "reviewer",
    "review_date",
    "review_notes",
]

EXTERNAL_FIELDS = [
    "event_id",
    "gsis_id",
    "player_name",
    "position",
    "season",
    "team",
    "diagnosis",
    "discovery_source",
    "discovery_url",
    "discovery_notes",
]

# ------------------------------------------------
# UTILITIES
# ------------------------------------------------

def read_csv(path):
    if not path.exists():
        return []

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)

    if fields is None:
        fields = list(rows[0].keys()) if rows else []

    with path.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fields,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)


def create_template(path, fields):
    if not path.exists():
        write_csv(path, [], fields)
        print("Created:", path.name)


def clean(value):
    return str(value or "").strip()


def norm(value):
    return re.sub(
        r"\s+",
        " ",
        clean(value).lower()
    )


def norm_id(value):
    return re.sub(
        r"[^A-Z0-9]",
        "",
        clean(value).upper()
    )


def parse_int(value):
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return None


def parse_date(value):
    value = clean(value)

    if not value:
        return None

    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%m/%d/%Y",
        "%Y-%m-%dT%H:%M:%S",
    ):
        try:
            return datetime.strptime(value[:19], fmt).date()
        except ValueError:
            continue

    return None


def yes(value):
    return norm(value) in {
        "yes", "true", "1", "accepted", "supported"
    }


def stable_id(*parts):
    value = "|".join(clean(p) for p in parts)
    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()[:16].upper()


def safe_int_text(value):
    number = parse_int(value)
    return str(number) if number is not None else ""


def search_url(name, season, diagnosis, team, domain=None):
    query = (
        f'"{name}" "{season}" "{diagnosis}" "{team}" NFL injury'
    )

    if domain:
        query = f"site:{domain} {query}"

    return (
        "https://www.google.com/search?q="
        + quote_plus(query)
    )


# ------------------------------------------------
# DOWNLOAD PUBLIC STRUCTURED DATA
# ------------------------------------------------


def download_csv_url(url, timeout=60):
    """
    Download a public CSV over HTTPS using requests and certifi.

    SSL certificate verification remains enabled.
    Returns a list of dictionaries, preserving compatibility
    with the existing GridironHealth pipeline.
    """

    import io
    import requests
    import certifi

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/csv,*/*"
    }

    last_error = None

    for attempt in range(1, 4):
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=timeout,
                verify=certifi.where()
            )

            response.raise_for_status()

            if not response.content:
                raise ValueError(
                    f"Empty response received from {url}"
                )

            content_type = response.headers.get(
                "Content-Type", ""
            ).lower()

            if "text/html" in content_type:
                raise ValueError(
                    f"Expected CSV but received HTML: {url}"
                )

            import pandas as pd

            dataframe = pd.read_csv(
                io.BytesIO(response.content),
                encoding="utf-8-sig",
                low_memory=False
            )

            if dataframe.empty:
                return []

            dataframe = dataframe.fillna("")

            return dataframe.to_dict(orient="records")

        except Exception as exc:
            last_error = exc

            if attempt < 3:
                time.sleep(attempt * 2)

    raise RuntimeError(
        f"Download failed after 3 attempts: {url}. "
        f"Final error: {last_error}"
    )



def download_historical_sources():
    print("\n[1/10] Downloading historical structured sources...")

    injury_rows = []
    transaction_rows = []
    errors = []

    for season in range(START_SEASON, END_SEASON + 1):

        injury_url = (
            "https://github.com/nflverse/nflverse-data/releases/"
            f"download/injuries/injuries_{season}.csv"
        )

        try:
            rows = download_csv_url(injury_url)

            for row in rows:
                row["_source_id"] = "NFLVERSE_INJURY_REPORTS"
                row["_source_url"] = injury_url
                row["_download_season"] = str(season)
                injury_rows.append(row)

            errors.append({
                "season": season,
                "dataset": "injury_reports",
                "status": "downloaded",
                "rows": len(rows),
                "url": injury_url,
                "error": "",
            })

        except Exception as exc:
            errors.append({
                "season": season,
                "dataset": "injury_reports",
                "status": "unavailable",
                "rows": 0,
                "url": injury_url,
                "error": str(exc),
            })

        transaction_url = (
            "https://github.com/nflverse/nflverse-data/releases/"
            f"download/transactions/transactions_{season}.csv"
        )

        try:
            rows = download_csv_url(transaction_url)

            for row in rows:
                row["_source_id"] = "NFLVERSE_TRANSACTIONS"
                row["_source_url"] = transaction_url
                row["_download_season"] = str(season)
                transaction_rows.extend([row])

            errors.append({
                "season": season,
                "dataset": "transactions",
                "status": "downloaded",
                "rows": len(rows),
                "url": transaction_url,
                "error": "",
            })

        except Exception as exc:
            errors.append({
                "season": season,
                "dataset": "transactions",
                "status": "unavailable",
                "rows": 0,
                "url": transaction_url,
                "error": str(exc),
            })

    RAW.mkdir(parents=True, exist_ok=True)

    write_csv(
        RAW / "nflverse_injury_reports_2013_2025.csv",
        injury_rows
    )

    write_csv(
        RAW / "nflverse_transactions_2013_2025.csv",
        transaction_rows
    )

    write_csv(
        OUTPUT["source_errors"],
        errors
    )

    print(f"Downloaded injury-report rows: {len(injury_rows):,}")
    print(f"Downloaded transaction rows: {len(transaction_rows):,}")

    return injury_rows, transaction_rows, errors


# ------------------------------------------------
# SOURCE CATALOG OUTPUT
# ------------------------------------------------

def write_source_catalog():
    write_csv(
        OUTPUT["source_catalog"],
        SOURCE_CATALOG,
        [
            "source_id",
            "publisher",
            "source_type",
            "url",
            "coverage",
            "research_role",
            "verification_authority",
            "documentation",
        ],
    )


# ------------------------------------------------
# BUILD CANDIDATE RECORDS
# ------------------------------------------------

def candidate_from_inventory(row):
    season = parse_int(row.get("season"))

    if season is None:
        return None

    if not START_SEASON <= season <= END_SEASON:
        return None

    name = clean(row.get("full_name"))
    gsis = clean(
        row.get("gsis_id")
        or row.get("normalized_gsis_id")
    )
    team = clean(row.get("team"))

    diagnosis = (
        clean(row.get("candidate_diagnosis_text"))
        or clean(row.get("report_primary_injury"))
        or clean(row.get("practice_primary_injury"))
        or clean(row.get("report_secondary_injury"))
        or clean(row.get("practice_secondary_injury"))
    )

    event_id = "GH_" + stable_id(
        gsis, season, team, diagnosis
    )

    return {
        "event_id": event_id,
        "gsis_id": gsis,
        "player_name": name,
        "position": clean(row.get("position")),
        "season": str(season),
        "team": team,
        "diagnosis_candidate": diagnosis,
        "candidate_origin": "existing_injury_report_inventory",
        "candidate_observation_count": 1,
        "discovery_url": "",
        "verification_status": "UNRESOLVED",
    }


def candidate_from_external(row):
    season = parse_int(row.get("season"))

    if season is None:
        return None

    if not START_SEASON <= season <= END_SEASON:
        return None

    gsis = clean(row.get("gsis_id"))
    name = clean(row.get("player_name"))
    team = clean(row.get("team"))
    diagnosis = clean(row.get("diagnosis"))

    event_id = clean(row.get("event_id")) or (
        "GH_" + stable_id(gsis, season, team, diagnosis, name)
    )

    return {
        "event_id": event_id,
        "gsis_id": gsis,
        "player_name": name,
        "position": clean(row.get("position")),
        "season": str(season),
        "team": team,
        "diagnosis_candidate": diagnosis,
        "candidate_origin": "external_research",
        "candidate_observation_count": 1,
        "discovery_url": clean(row.get("discovery_url")),
        "verification_status": "UNRESOLVED",
    }


def candidate_from_transaction(row):
    season = parse_int(
        row.get("_download_season")
        or row.get("season")
    )

    if season is None:
        return None

    description = clean(row.get("description"))
    transaction_type = clean(row.get("transaction_type"))

    text = norm(description + " " + transaction_type)

    injury_terms = (
        "injured reserve",
        "reserve/injured",
        "injury",
        "physically unable to perform",
        "pup",
        "non-football injury",
        "season-ending",
    )

    if not any(term in text for term in injury_terms):
        return None

    gsis = clean(row.get("gsis_id"))
    name = clean(row.get("full_name"))
    team = clean(row.get("from_team") or row.get("to_team"))

    event_id = "TX_" + stable_id(
        gsis, season, team, description
    )

    return {
        "event_id": event_id,
        "gsis_id": gsis,
        "player_name": name,
        "position": "",
        "season": str(season),
        "team": team,
        "diagnosis_candidate": description,
        "candidate_origin": "historical_transaction",
        "candidate_observation_count": 1,
        "discovery_url": clean(row.get("_source_url")),
        "verification_status": "UNRESOLVED",
    }


# ------------------------------------------------
# CONSOLIDATE DISCOVERY SOURCES
# ------------------------------------------------

def build_discovery(
    inventory,
    external,
    downloaded_injuries,
    transactions,
):
    print("\n[2/10] Building consolidated discovery register...")

    records = {}

    def add(candidate):
        if not candidate:
            return

        event_id = candidate["event_id"]

        if event_id not in records:
            records[event_id] = candidate
            records[event_id]["discovery_sources"] = set()
        else:
            records[event_id]["candidate_observation_count"] += (
                candidate.get("candidate_observation_count", 1)
            )

        records[event_id]["discovery_sources"].add(
            candidate["candidate_origin"]
        )

        if not records[event_id].get("gsis_id"):
            records[event_id]["gsis_id"] = candidate.get("gsis_id", "")

        if not records[event_id].get("player_name"):
            records[event_id]["player_name"] = candidate.get(
                "player_name", ""
            )

    for row in inventory:
        add(candidate_from_inventory(row))

    for row in external:
        add(candidate_from_external(row))

    for row in transactions:
        add(candidate_from_transaction(row))

    # Directly downloaded injury report rows can add candidates
    # that are absent from the locally prepared inventory.
    for row in downloaded_injuries:
        add(candidate_from_inventory({
            **row,
            "full_name": (
                row.get("full_name")
                or row.get("player_name")
                or ""
            ),
            "candidate_diagnosis_text": (
                row.get("report_primary_injury")
                or row.get("primary_injury")
                or row.get("report_secondary_injury")
                or ""
            ),
            "season": row.get("season") or row.get("_download_season"),
        }))

    output = []

    for event in records.values():
        event["discovery_sources"] = ";".join(
            sorted(event["discovery_sources"])
        )

        name = event.get("player_name", "")
        season = event.get("season", "")
        diagnosis = event.get("diagnosis_candidate", "")
        team = event.get("team", "")

        event["general_search_url"] = search_url(
            name, season, diagnosis, team
        )
        event["nfl_search_url"] = search_url(
            name, season, diagnosis, team, "nfl.com"
        )
        event["ap_search_url"] = search_url(
            name, season, diagnosis, team, "apnews.com"
        )
        event["reuters_search_url"] = search_url(
            name, season, diagnosis, team, "reuters.com"
        )
        event["espn_search_url"] = search_url(
            name, season, diagnosis, team, "espn.com"
        )

        event["event_review_required"] = "yes"
        event["source_evidence_required"] = "yes"

        output.append(event)

    output.sort(
        key=lambda x: (
            parse_int(x.get("season")) or 0,
            x.get("player_name", ""),
            x.get("event_id", ""),
        )
    )

    write_csv(
        OUTPUT["discovery"],
        output
    )

    print(f"Unique discovery candidates: {len(output):,}")

    return output


# ------------------------------------------------
# LOAD EVENT ADJUDICATION AND EVIDENCE
# ------------------------------------------------

def load_review_data():
    print("\n[3/10] Loading event claims and evidence...")

    event_claims = read_csv(INPUT["event_claims"])
    evidence = read_csv(INPUT["evidence"])

    print(f"Event adjudication rows: {len(event_claims):,}")
    print(f"Source evidence rows: {len(evidence):,}")

    return event_claims, evidence


# ------------------------------------------------
# EVIDENCE REVIEW CHECKS
# ------------------------------------------------

def validate_evidence_rows(discovery, evidence):
    print("\n[4/10] Checking evidence records...")

    known_ids = {
        row["event_id"]
        for row in discovery
    }

    grouped = defaultdict(list)
    rejected = []

    for source in evidence:
        reasons = []

        event_id = clean(source.get("event_id"))
        url = clean(source.get("source_url"))
        publisher = clean(source.get("source_publisher"))

        if event_id not in known_ids:
            reasons.append("Event ID absent from discovery register.")

        if not url.startswith(("https://", "http://")):
            reasons.append("Invalid or missing source URL.")

        if not publisher:
            reasons.append("Publisher missing.")

        if not clean(source.get("source_type")):
            reasons.append("Source type missing.")

        if not yes(source.get("reviewed_full_text")):
            reasons.append("Full source text has not been reviewed.")

        if not clean(source.get("claim_excerpt")):
            reasons.append("Supporting source excerpt missing.")

        if norm(source.get("review_status")) != "accepted":
            reasons.append("Source review status is not accepted.")

        if not clean(source.get("reviewer")):
            reasons.append("Reviewer field missing.")

        if not parse_date(source.get("review_date")):
            reasons.append("Valid review date missing.")

        if reasons:
            rejected.append({
                **source,
                "rejection_reason": " ".join(reasons),
            })
            continue

        grouped[event_id].append(source)

    write_csv(
        OUTPUT["rejected_evidence"],
        rejected,
        EVIDENCE_FIELDS + ["rejection_reason"]
    )

    print(f"Accepted evidence records: {sum(len(v) for v in grouped.values()):,}")
    print(f"Rejected evidence records: {len(rejected):,}")

    return grouped, rejected


# ------------------------------------------------
# CLAIM-LEVEL ADJUDICATION
# ------------------------------------------------

def adjudicate(event, sources):
    reasons = []

    if not sources:
        return "UNRESOLVED", "No reviewed source evidence."

    primary = [
        s for s in sources
        if yes(s.get("official_primary_source"))
    ]

    independent = [
        s for s in sources
        if yes(s.get("independent_source"))
    ]

    primary_urls = {
        clean(s.get("source_url")).rstrip("/")
        for s in primary
    }

    independent_urls = {
        clean(s.get("source_url")).rstrip("/")
        for s in independent
    }

    independent_publishers = {
        norm(s.get("source_publisher"))
        for s in independent
    }

    if not primary:
        reasons.append("No official primary source.")

    if not (independent_urls - primary_urls):
        reasons.append("No separate independent source URL.")

    if not independent_publishers:
        reasons.append("No independent publisher.")

    # Require at least two genuinely separate source records.
    if len(sources) < 2:
        reasons.append("Fewer than two reviewed source records.")

    claims = {
        "diagnosis": "claim_diagnosis",
        "injury date": "claim_injury_date",
        "injury game": "claim_injury_game",
        "season-ending status": "claim_season_ending",
        "anatomy": "claim_anatomy",
        "subtype": "claim_subtype",
        "event context": "claim_event_context",
    }

    for label, field in claims.items():
        if not any(yes(s.get(field)) for s in sources):
            reasons.append(f"No source supports {label}.")

    # Important claims must have independent corroboration.
    corroborated_claims = [
        "claim_diagnosis",
        "claim_injury_date",
        "claim_season_ending",
    ]

    for field in corroborated_claims:
        if not any(
            yes(s.get(field)) and yes(s.get("independent_source"))
            for s in sources
        ):
            reasons.append(
                f"No independent source corroborates {field}."
            )

    season = parse_int(event.get("season"))

    if season is None or not START_SEASON <= season <= END_SEASON:
        reasons.append("Season outside 2013-2025.")

    if not clean(event.get("gsis_id")):
        reasons.append("GSIS player identity missing.")

    if not clean(event.get("player_name")):
        reasons.append("Player name missing.")

    if not clean(event.get("diagnosis")):
        reasons.append("Specific diagnosis missing.")

    if norm(event.get("injury_category")) not in ELIGIBLE_CATEGORIES:
        reasons.append("Ineligible or missing injury category.")

    for field in ("anatomical_location", "injury_subtype"):
        if not clean(event.get(field)):
            reasons.append(f"{field} missing.")

    if not parse_date(event.get("injury_date")):
        reasons.append("Valid injury date missing.")

    context = norm(event.get("event_context"))

    if context not in VALID_CONTEXTS:
        reasons.append("Event context not established.")

    if context == "game":
        if not clean(event.get("injury_game_id")):
            reasons.append("Game injury has no game ID.")

    if norm(event.get("season_ending_status")) != (
        "verified_season_ending"
    ):
        reasons.append("Season-ending status not verified.")

    if norm(event.get("event_disposition")) == "exclude":
        return "EXCLUDED", "Reviewer explicitly excluded event."

    if reasons:
        return "UNRESOLVED", "; ".join(sorted(set(reasons)))

    return "VERIFIED", "All automated evidence requirements passed."


# ------------------------------------------------
# SCHEDULE AND SNAP LOOKUPS
# ------------------------------------------------

def schedule_lookups(schedule):
    by_game = {}
    by_season = {}

    for row in schedule:
        season = parse_int(row.get("season"))
        game_id = clean(row.get("game_id"))

        if season is None or not game_id:
            continue

        by_game[(season, game_id)] = row
        by_season[season] = by_season.get(season, 0) + 1

    return by_game, by_season


def snap_lookup(snap):
    lookup = defaultdict(list)

    for row in snap:
        gsis = norm_id(row.get("gsis_id"))
        season = parse_int(row.get("season"))

        if not gsis or season is None:
            continue

        lookup[gsis].append(row)

    return lookup


def game_type_allowed(value):
    value = norm(value)
    return value in REGULAR_TYPES or value in POSTSEASON_TYPES


def total_snaps(row):
    value = parse_int(row.get("total_snaps"))

    if value is not None:
        return value

    parts = [
        parse_int(row.get("offensive_snaps")),
        parse_int(row.get("defensive_snaps")),
        parse_int(row.get("special_teams_snaps")),
    ]

    if any(x is None for x in parts):
        return None

    return sum(parts)


# ------------------------------------------------
# EXPOSURE LINKAGE
# ------------------------------------------------

def link_exposure(event, player_games, schedule_by_game):
    result = dict(event)

    gsis = norm_id(event.get("gsis_id"))
    injury_date = parse_date(event.get("injury_date"))
    context = norm(event.get("event_context"))
    season = parse_int(event.get("season"))
    injury_game_id = clean(event.get("injury_game_id"))

    if not gsis:
        result["exposure_link_status"] = "MISSING_GSIS_ID"
        return result

    games = player_games.get(gsis, [])

    # Sort all available games across seasons.
    dated_games = []

    for game in games:
        game_season = parse_int(game.get("season"))
        game_id = clean(game.get("game_id"))

        schedule = schedule_by_game.get((game_season, game_id))

        if not schedule:
            continue

        date = parse_date(
            schedule.get("gameday")
            or schedule.get("game_date")
        )

        if date is None:
            continue

        dated_games.append((date, game, schedule))

    dated_games.sort(key=lambda x: x[0])

    result["exposure_link_status"] = "PLAYER_FOUND"
    result["injury_game_snap_record_available"] = "no"

    injury_game_row = None

    if context == "game":
        injury_game_row = next(
            (
                game
                for _, game, _ in dated_games
                if parse_int(game.get("season")) == season
                and clean(game.get("game_id")) == injury_game_id
            ),
            None
        )

        if injury_game_row:
            result["injury_game_snap_record_available"] = "yes"

    # Copy the precomputed metrics from the existing panel.
    # The current injury-game row is the index row.
    if injury_game_row:
        for key, value in injury_game_row.items():
            if (
                key.startswith("previous_")
                or key.startswith("prior_")
                or key.startswith("season_to_date")
                or key.startswith("average_")
                or key.startswith("recent_")
                or key.startswith("pre_injury")
            ):
                result[key] = value

    # Practice injuries: use the last completed game before
    # the actual injury date; do not invent an injury game.
    if context != "game" and injury_date:
        prior = [
            (date, game)
            for date, game, _ in dated_games
            if date < injury_date
            and game_type_allowed(game.get("game_type"))
        ]

        prior.sort(key=lambda x: x[0])

        if prior:
            _, last_game = prior[-1]
            result["last_completed_game_before_injury"] = (
                last_game.get("game_id", "")
            )
            result["last_completed_game_snaps"] = (
                total_snaps(last_game)
            )

    # First later regular/postseason game with >=1 snap.
    later = []

    if injury_date:
        for date, game, schedule in dated_games:
            if date <= injury_date:
                continue

            if not game_type_allowed(game.get("game_type")):
                continue

            snaps = total_snaps(game)

            if snaps is None or snaps < 1:
                continue

            later.append((date, game, schedule, snaps))

    if later:
        date, game, schedule, snaps = later[0]

        result["return_game_date"] = date.isoformat()
        result["return_game_id"] = game.get("game_id", "")
        result["return_game_season"] = game.get("season", "")
        result["return_game_total_snaps"] = snaps
        result["return_to_action_status"] = "FOUND"
    else:
        result["return_game_date"] = ""
        result["return_game_id"] = ""
        result["return_game_season"] = ""
        result["return_game_total_snaps"] = ""
        result["return_to_action_status"] = "NOT_FOUND"

    return result


# ------------------------------------------------
# EVENT MASTER BUILD
# ------------------------------------------------

def build_event_masters(
    discovery,
    claims,
    evidence,
    exposure,
    schedule,
):
    print("\n[5/10] Adjudicating event records...")

    evidence_by_event, rejected = validate_evidence_rows(
        discovery,
        evidence
    )

    discovery_ids = {
        row["event_id"]: row
        for row in discovery
    }

    # Only manually adjudicated event rows can enter verification.
    claims_by_id = {}

    for claim in claims:
        event_id = clean(claim.get("event_id"))

        if event_id:
            claims_by_id[event_id] = claim

    schedule_by_game, _ = schedule_lookups(schedule)
    player_games = snap_lookup(exposure)

    verified = []
    unresolved = []
    excluded = []

    for event_id, candidate in discovery_ids.items():

        claim = claims_by_id.get(event_id)

        if not claim:
            row = dict(candidate)
            row["verification_status"] = "UNRESOLVED"
            row["verification_reason"] = (
                "No event-level adjudication record supplied."
            )
            unresolved.append(row)
            continue

        sources = evidence_by_event.get(event_id, [])

        status, reason = adjudicate(claim, sources)

        # Validate actual schedule match for game injuries.
        if status == "VERIFIED" and norm(
            claim.get("event_context")
        ) == "game":

            season = parse_int(claim.get("season"))
            game_id = clean(claim.get("injury_game_id"))

            scheduled = schedule_by_game.get((season, game_id))

            if not scheduled:
                status = "UNRESOLVED"
                reason = "Game ID absent from schedule."

            else:
                event_date = parse_date(claim.get("injury_date"))
                scheduled_date = parse_date(
                    scheduled.get("gameday")
                    or scheduled.get("game_date")
                )

                team = norm(claim.get("team"))
                teams = {
                    norm(scheduled.get("home_team")),
                    norm(scheduled.get("away_team")),
                }

                if team not in teams:
                    status = "UNRESOLVED"
                    reason = "Team does not match scheduled game."

                elif event_date != scheduled_date:
                    status = "UNRESOLVED"
                    reason = "Injury date does not match game date."

        row = dict(candidate)
        row.update(claim)
        row["accepted_source_count"] = len(sources)
        row["verification_status"] = status
        row["verification_reason"] = reason

        if status == "VERIFIED":
            linked = link_exposure(
                row,
                player_games,
                schedule_by_game
            )
            verified.append(linked)

        elif status == "EXCLUDED":
            excluded.append(row)

        else:
            unresolved.append(row)

    write_csv(OUTPUT["verified"], verified)
    write_csv(OUTPUT["unresolved"], unresolved)
    write_csv(OUTPUT["excluded"], excluded)

    print(f"Verified events: {len(verified):,}")
    print(f"Unresolved events: {len(unresolved):,}")
    print(f"Excluded events: {len(excluded):,}")

    return verified, unresolved, excluded, rejected


# ------------------------------------------------
# COMPARISON CANDIDATES
# ------------------------------------------------

def build_comparison_candidates(verified, exposure):
    print("\n[6/10] Building preliminary comparison candidates...")

    grouped = defaultdict(list)

    for row in exposure:
        gsis = norm_id(row.get("gsis_id"))
        season = parse_int(row.get("season"))

        if gsis and season is not None:
            grouped[(season, parse_int(row.get("week")),
                     norm(row.get("game_type")),
                     norm(row.get("position")))].append(row)

    comparisons = []

    for event in verified:
        season = parse_int(event.get("season"))
        week = parse_int(event.get("week"))
        game_type = norm(event.get("game_type"))
        position = norm(event.get("position"))
        case_gsis = norm_id(event.get("gsis_id"))

        key = (season, week, game_type, position)

        for row in grouped.get(key, []):
            control_id = norm_id(row.get("gsis_id"))

            if not control_id or control_id == case_gsis:
                continue

            comparisons.append({
                "index_event_id": event.get("event_id", ""),
                "comparison_gsis_id": row.get("gsis_id", ""),
                "comparison_player_name": row.get("player_name", ""),
                "season": season,
                "week": week,
                "game_type": game_type,
                "position": position,
                "comparison_game_id": row.get("game_id", ""),
                "comparison_total_snaps": total_snaps(row),
                "comparison_status": (
                    "PROVISIONAL_MATCH_NOT_HEALTHY_CONTROL"
                ),
                "eligibility_review_required": "yes",
                "matching_rule": (
                    "same season, week, game type and position"
                ),
            })

    write_csv(OUTPUT["comparison"], comparisons)

    print(f"Provisional comparison observations: {len(comparisons):,}")

    return comparisons


# ------------------------------------------------
# AUDIT
# ------------------------------------------------

def write_audit(
    inventory,
    exposure,
    schedule,
    injury_downloads,
    transaction_downloads,
    discovery,
    claims,
    evidence,
    verified,
    unresolved,
    excluded,
    comparisons,
    rejected,
):
    print("\n[7/10] Writing quality audit...")

    seasons = sorted({
        parse_int(row.get("season"))
        for row in discovery
        if parse_int(row.get("season")) is not None
    })

    lines = [
        "GRIDIRONHEALTH EVENT DISCOVERY AND VERIFICATION AUDIT",
        "=" * 72,
        f"Research scope: {START_SEASON}-{END_SEASON}",
        "",
        "INPUT DATA",
        f"Original inventory observations: {len(inventory):,}",
        f"Player-game exposure rows: {len(exposure):,}",
        f"Schedule rows: {len(schedule):,}",
        "",
        "EXTERNAL STRUCTURED SOURCES",
        f"Downloaded injury report rows: {len(injury_downloads):,}",
        f"Downloaded transaction rows: {len(transaction_downloads):,}",
        "",
        "DISCOVERY",
        f"Consolidated candidates: {len(discovery):,}",
        f"Seasons represented: {seasons}",
        "",
        "EVENT ADJUDICATION",
        f"Event claim records: {len(claims):,}",
        f"Evidence records submitted: {len(evidence):,}",
        f"Evidence records rejected by structural checks: {len(rejected):,}",
        f"Verified events: {len(verified):,}",
        f"Unresolved events: {len(unresolved):,}",
        f"Excluded events: {len(excluded):,}",
        "",
        "COMPARISON",
        f"Provisional comparison observations: {len(comparisons):,}",
        "",
        "QUALITY RULES",
        "- Search links are not evidence.",
        "- A URL is not proof that a claim is true.",
        "- Full source content must be reviewed.",
        "- Official primary and independent corroboration are required.",
        "- Diagnosis, date, season-ending status and subtype are checked.",
        "- Game injuries must match the schedule.",
        "- Unresolved events are excluded from the verified master.",
        "- Injury report rows are not assumed to be unique events.",
        "- Transaction records are not assumed to prove diagnoses.",
        "- Return-to-action is participation, not medical recovery.",
        "- Comparison candidates are not confirmed healthy controls.",
        "",
        "COMPLETENESS LIMITATION",
        "Public historical data cannot prove that every NFL injury",
        "was publicly documented or discovered. This pipeline creates",
        "an auditable population of discovered and adjudicated events.",
        "It does not certify absolute population completeness.",
        "",
        "PIPELINE FINISHED",
    ]

    OUTPUT["audit"].write_text(
        "\n".join(lines),
        encoding="utf-8"
    )


# ------------------------------------------------
# MAIN
# ------------------------------------------------

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)

    print("=" * 72)
    print("GRIDIRONHEALTH: COMPLETE DISCOVERY + VERIFICATION PIPELINE")
    print("=" * 72)

    # Create editable input templates without overwriting user work.
    create_template(INPUT["external"], EXTERNAL_FIELDS)
    create_template(INPUT["event_claims"], EVENT_CLAIM_FIELDS)
    create_template(INPUT["evidence"], EVIDENCE_FIELDS)

    write_source_catalog()

    # Load existing project data.
    inventory = read_csv(INPUT["inventory"])
    exposure = read_csv(INPUT["exposure"])
    schedule = read_csv(INPUT["schedule"])
    external = read_csv(INPUT["external"])

    if not inventory:
        raise RuntimeError(
            "Missing injury_research_inventory.csv. "
            "Run the existing inventory pipeline first."
        )

    if not exposure:
        raise RuntimeError(
            "Missing player_game_exposure_panel.csv."
        )

    if not schedule:
        raise RuntimeError(
            "Missing schedule_2013_2025.csv."
        )

    print(f"Existing candidate rows: {len(inventory):,}")
    print(f"Exposure rows: {len(exposure):,}")
    print(f"Schedule rows: {len(schedule):,}")

    # Download structured historical sources.
    injury_downloads, transaction_downloads, download_errors = (
        download_historical_sources()
    )

    # Consolidate discovery sources.
    discovery = build_discovery(
        inventory,
        external,
        injury_downloads,
        transaction_downloads,
    )

    # Load manual event claims and source evidence.
    claims, evidence = load_review_data()

    # Verify only events with reviewed evidence.
    verified, unresolved, excluded, rejected = build_event_masters(
        discovery,
        claims,
        evidence,
        exposure,
        schedule,
    )

    # Build a preliminary, explicitly non-healthy comparison pool.
    comparisons = build_comparison_candidates(
        verified,
        exposure,
    )

    # Write audit.
    write_audit(
        inventory,
        exposure,
        schedule,
        injury_downloads,
        transaction_downloads,
        discovery,
        claims,
        evidence,
        verified,
        unresolved,
        excluded,
        comparisons,
        rejected,
    )

    print("\n" + "=" * 72)
    print("GRIDIRONHEALTH PIPELINE COMPLETE")
    print("=" * 72)

    print(f"Discovery candidates: {len(discovery):,}")
    print(f"Verified events: {len(verified):,}")
    print(f"Unresolved events: {len(unresolved):,}")
    print(f"Excluded events: {len(excluded):,}")
    print(f"Comparison candidates: {len(comparisons):,}")
    print(f"Source download issues: {len(download_errors):,}")

    print("\nOUTPUT FILES")

    for name, path in OUTPUT.items():
        print(f"{name}: {path}")

    print("\nIMPORTANT:")
    print("Only events passing the evidence checks enter the verified master.")
    print("Unresolved events are retained for further source research.")


if __name__ == "__main__":
    main()
