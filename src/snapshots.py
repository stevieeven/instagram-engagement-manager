
import sqlite3

from datetime import datetime, timezone

from src.repository import upsert_user


def persist_follower_snapshot(
        conn: sqlite3.Connection,
        followers: dict[str, str],
        expected_count: int | None = None,
        extraction_complete: bool = False
) -> int:
    """
    Persist a follower snapshot and reconcile
    current follower relationships.

    followers:
        Dictionary of user IDs and usernames.

    expected_count:
        Expected source population.

    extraction_complete:
        Whether the caller has independently
        established extraction completeness.

    The caller owns the database transaction.
    """

    observed_at = datetime.now(
        timezone.utc
    ).isoformat()

    retrieved_count = len(followers)

    is_complete = (
            extraction_complete
            and expected_count is not None
            and retrieved_count == expected_count
    )

    status = "SUCCESS" if is_complete else "PARTIAL"

    cursor = conn.execute("""
        INSERT INTO follower_snapshots (
            started_at,
            expected_count,
            retrieved_count,
            status,
            is_complete
        )
        VALUES (?, ?, ?, ?, ?)
    """, (
        observed_at,
        expected_count,
        retrieved_count,
        "RUNNING",
        0
    ))

    snapshot_id = cursor.lastrowid

    for user_id, username in followers.items():

        user_id = str(user_id)

        upsert_user(
            conn,
            user_id=user_id,
            username=username,
            observed_at=observed_at
        )

        # Persist historical snapshot membership
        conn.execute("""
            INSERT INTO follower_snapshot_members (
                snapshot_id,
                user_id,
                observed_at
            )
            VALUES (?, ?, ?)
        """, (
            snapshot_id,
            user_id,
            observed_at
        ))

        # Record positive follower observations
        conn.execute("""
            INSERT INTO followers (
                user_id,
                first_seen_at,
                last_seen_at,
                is_current
            )
            VALUES (?, ?, ?, 1)

            ON CONFLICT(user_id) DO UPDATE SET
                last_seen_at = excluded.last_seen_at,
                is_current = 1

        """, (
            user_id,
            observed_at,
            observed_at
        ))

    # Only reconcile missing followers when
    # extraction completeness is established.
    if is_complete:

        conn.execute("""
            UPDATE followers
            SET is_current = 0

            WHERE is_current = 1

            AND NOT EXISTS (
                SELECT 1
                FROM follower_snapshot_members sm
                WHERE sm.snapshot_id = ?
                AND sm.user_id = followers.user_id
            )
        """, (snapshot_id,))

    conn.execute("""
        UPDATE follower_snapshots
        SET completed_at = ?,
            status = ?,
            is_complete = ?
        WHERE snapshot_id = ?
    """, (
        datetime.now(timezone.utc).isoformat(),
        status,
        int(is_complete),
        snapshot_id
    ))

    return snapshot_id
