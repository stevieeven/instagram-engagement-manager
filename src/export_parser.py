
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class RelationshipRecord:
    username: str
    relationship_type: str
    relationship_at: str
    profile_url: str
    source_file: str


def normalize_username(username: str) -> str:
    normalized = username.strip().lower()

    if not normalized:
        raise ValueError("Empty username encountered.")

    return normalized


def normalize_timestamp(timestamp: int) -> str:
    return datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc
    ).isoformat()


def load_json(path: Path):
    with path.open("r", encoding="utf-8-sig") as file:
        return json.load(file)


def parse_followers(path: Path) -> list[RelationshipRecord]:

    data = load_json(path)

    if not isinstance(data, list):
        raise ValueError("Unexpected followers schema.")

    records = []

    for item in data:

        entries = item["string_list_data"]

        if len(entries) != 1:
            raise ValueError("Unexpected follower entry count.")

        entry = entries[0]

        records.append(
            RelationshipRecord(
                username=normalize_username(entry["value"]),
                relationship_type="follower",
                relationship_at=normalize_timestamp(
                    entry["timestamp"]
                ),
                profile_url=entry["href"],
                source_file=path.name
            )
        )

    return records


def parse_following(path: Path) -> list[RelationshipRecord]:

    data = load_json(path)

    records = []

    for item in data["relationships_following"]:

        entries = item["string_list_data"]

        if len(entries) != 1:
            raise ValueError("Unexpected following entry count.")

        entry = entries[0]

        records.append(
            RelationshipRecord(
                username=normalize_username(item["title"]),
                relationship_type="following",
                relationship_at=normalize_timestamp(
                    entry["timestamp"]
                ),
                profile_url=entry["href"],
                source_file=path.name
            )
        )

    return records
