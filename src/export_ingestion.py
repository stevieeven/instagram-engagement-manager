
import hashlib

from datetime import datetime, timezone
from pathlib import Path

from src.database import get_connection

from src.export_parser import (
    parse_followers,
    parse_following
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent

EXPORT_ROOT = (
        PROJECT_ROOT
        / "data"
        / "exports"
        / "instagram-export"
        / "connections"
        / "followers_and_following"
)


def calculate_checksum(files: list[Path]) -> str:

    batch_hash = hashlib.sha256()

    for path in sorted(files, key=lambda p: p.name):

        file_hash = hashlib.sha256()

        with path.open("rb") as file:

            for chunk in iter(
                    lambda: file.read(65536),
                    b""
            ):
                file_hash.update(chunk)

        batch_hash.update(
            path.name.encode("utf-8")
        )

        batch_hash.update(b"\x00")
        batch_hash.update(file_hash.digest())

    return batch_hash.hexdigest()


def ingest_export(
        export_root: Path = EXPORT_ROOT
) -> int:

    print("\n--- EXPORT INGESTION ---")

    follower_files = sorted(
        export_root.glob("followers_*.json")
    )

    following_file = export_root / "following.json"

    if not follower_files:
        raise FileNotFoundError(
            "No follower export files found."
        )

    if not following_file.is_file():
        raise FileNotFoundError(
            "Following export file not found."
        )

    source_files = [
        *follower_files,
        following_file
    ]

    checksum = calculate_checksum(source_files)

    print(f"Source files: {len(source_files)}")
    print(f"Batch checksum: {checksum}")

    followers = []

    for path in follower_files:
        followers.extend(parse_followers(path))

    following = parse_following(following_file)

    records = followers + following

    print(f"Followers parsed: {len(followers)}")
    print(f"Following parsed: {len(following)}")
    print(f"Total relationships: {len(records)}")

    unique_keys = {
        (record.username, record.relationship_type)
        for record in records
    }

    if len(unique_keys) != len(records):
        raise ValueError(
            "Duplicate relationships detected."
        )

    # Verify that source files did not change
    # during parsing.
    if calculate_checksum(source_files) != checksum:
        raise RuntimeError(
            "Source files changed during ingestion."
        )

    imported_at = datetime.now(
        timezone.utc
    ).isoformat()

    conn = get_connection()

    try:

        with conn:

            # Serialize concurrent batch writers.
            conn.execute("BEGIN IMMEDIATE")

            existing = conn.execute("""
                SELECT batch_id, status
                FROM export_batches
                WHERE source_checksum = ?
            """, (checksum,)).fetchone()

            if existing:

                if existing["status"] != "SUCCESS":
                    raise RuntimeError(
                        "Existing batch is not successful."
                    )

                print(
                    f"Batch {existing['batch_id']} "
                    "already imported."
                )

                print("No new records inserted.")

                return 0

            cursor = conn.execute("""
                INSERT INTO export_batches (
                    source,
                    source_checksum,
                    imported_at,
                    follower_count,
                    following_count,
                    status
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                "instagram_official_export",
                checksum,
                imported_at,
                len(followers),
                len(following),
                "RUNNING"
            ))

            batch_id = cursor.lastrowid

            conn.executemany("""
                INSERT INTO export_relationships (
                    batch_id,
                    username,
                    relationship_type,
                    relationship_at,
                    profile_url,
                    source_file
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, [
                (
                    batch_id,
                    record.username,
                    record.relationship_type,
                    record.relationship_at,
                    record.profile_url,
                    record.source_file
                )
                for record in records
            ])

            persisted = conn.execute("""
                SELECT
                    relationship_type,
                    COUNT(*) AS record_count
                FROM export_relationships
                WHERE batch_id = ?
                GROUP BY relationship_type
            """, (batch_id,)).fetchall()

            counts = {
                row["relationship_type"]:
                    row["record_count"]
                for row in persisted
            }

            if (
                    counts.get("follower", 0)
                    != len(followers)
                    or counts.get("following", 0)
                    != len(following)
            ):
                raise RuntimeError(
                    "Persisted relationship count mismatch."
                )

            conn.execute("""
                UPDATE export_batches
                SET status = 'SUCCESS'
                WHERE batch_id = ?
            """, (batch_id,))

        print(f"Batch ID: {batch_id}")
        print("Record reconciliation: PASS")
        print("Batch status: SUCCESS")
        print(f"Records inserted: {len(records)}")

        return len(records)

    finally:

        conn.close()
