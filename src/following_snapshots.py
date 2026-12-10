import sqlite3

from datetime import datetime, timezone

from src.repository import upsert_user


def persist_following_snapshot(
        conn: sqlite3.Connection,
        following: dict[str, str],
        expected_count: int | None = None,
        extraction_complete: bool = False,
) -> int:
    """
    Persist a following snapshot and reconcile
    observed outgoing relationships.

    Returns the persisted snapshot ID.

    Transaction ownership belongs to the caller.
    """

    if expected_count is not None:

        if (
                isinstance(expected_count, bool)
                or not isinstance(expected_count, int)
                or expected_count < 0
        ):
            raise ValueError(
                "expected_count must be a nonnegative integer"
            )

    if not isinstance(extraction_complete, bool):
        raise ValueError(
            "extraction_complete must be a boolean"
        )

    normalized = {}

    for user_id, username in following.items():

        if (
                user_id is None
                or not str(user_id).strip()
                or not isinstance(username, str)
                or not username.strip()
        ):
            raise ValueError(
                "Invalid following account identity"
            )

        normalized_id = str(user_id).strip()

        if normalized_id in normalized:
            raise ValueError(
                "Duplicate normalized user ID"
            )

        normalized[normalized_id] = username.strip()

    observed_at = datetime.now(
        timezone.utc
    ).isoformat()

    retrieved_count = len(normalized)

    is_complete = (
            extraction_complete
            and expected_count is not None
            and retrieved_count == expected_count
    )

    status = (
        "SUCCESS"
        if is_complete
        else "PARTIAL"
    )

    cursor = conn.execute(
        """
        INSERT INTO following_snapshots (
            started_at,
            expected_count,
            retrieved_count,
            status,
            is_complete
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            observed_at,
            expected_count,
            0,
            "RUNNING",
            0,
        ),
    )

    snapshot_id = cursor.lastrowid

    for user_id, username in normalized.items():

        # Maintain the shared identity layer.

        upsert_user(
            conn,
            user_id,
            username,
            observed_at,
        )

        # Maintain the outgoing relationship.

        conn.execute(
            """
            INSERT INTO following (
                user_id,
                first_seen_at,
                last_seen_at,
                is_current
            )
            VALUES (?, ?, ?, 1)

            ON CONFLICT(user_id)
            DO UPDATE SET
                last_seen_at = excluded.last_seen_at,
                is_current = 1
            """,
            (
                user_id,
                observed_at,
                observed_at,
            ),
        )

        # Record snapshot membership.

        conn.execute(
            """
            INSERT INTO following_snapshot_members (
                snapshot_id,
                user_id,
                observed_at
            )
            VALUES (?, ?, ?)
            """,
            (
                snapshot_id,
                user_id,
                observed_at,
            ),
        )

    # Only reconcile absent relationships when
    # extraction completeness is established.

    if is_complete:

        conn.execute(
            """
            UPDATE following

            SET is_current = 0

            WHERE is_current = 1

            AND NOT EXISTS (

                SELECT 1

                FROM following_snapshot_members sm

                WHERE sm.snapshot_id = ?

                AND sm.user_id = following.user_id

            )
            """,
            (snapshot_id,),
        )

    # Validate persisted snapshot membership.

    persisted_count = conn.execute(
        """
        SELECT COUNT(*)

        FROM following_snapshot_members

        WHERE snapshot_id = ?
        """,
        (snapshot_id,),
    ).fetchone()[0]

    if persisted_count != retrieved_count:

        raise RuntimeError(
            "Following snapshot membership "
            "reconciliation failed"
        )

    # Finalize snapshot metadata.

    conn.execute(
        """
        UPDATE following_snapshots

        SET completed_at = ?,
            retrieved_count = ?,
            status = ?,
            is_complete = ?

        WHERE snapshot_id = ?
        """,
        (
            datetime.now(timezone.utc).isoformat(),
            retrieved_count,
            status,
            int(is_complete),
            snapshot_id,
        ),
    )

    return snapshot_id