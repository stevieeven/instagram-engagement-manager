
"""Persistent relationship action history."""

from datetime import datetime, timezone
from enum import Enum

from src.database import get_connection
from src.trimming_policy import TrimOperation
from src.trimming_execution import (
    ExecutionStatus,
    ExecutionResult,
    RelationshipState,
    normalize_user_id,
)


class ExecutionSource(str, Enum):

    MANUAL = "MANUAL"
    API = "API"


def normalize_timestamp(value: str) -> str:

    if not isinstance(value, str):
        raise TypeError("Timestamp must be a string")

    parsed = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if parsed.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")

    return parsed.astimezone(timezone.utc).isoformat()


def validate_relationship_state(state):

    if state is None:
        return

    if not isinstance(state, RelationshipState):
        raise TypeError("Invalid relationship state")

    if (
            not isinstance(state.following, bool)
            or not isinstance(state.followed_by, bool)
    ):
        raise ValueError("Relationship attributes must be boolean")


def target_exists(state, operation):

    if operation == TrimOperation.REMOVE_FOLLOWERS:
        return state.followed_by

    return state.following


def record_action(
        result: ExecutionResult,
        source: ExecutionSource,
        *,
        verified_at: str | None = None,
        manifest_fingerprint: str | None = None,
) -> int:

    """Persist one relationship action and return its ID."""

    if not isinstance(result, ExecutionResult):
        raise TypeError("Invalid execution result")

    if not isinstance(source, ExecutionSource):
        raise TypeError("Invalid execution source")

    if not isinstance(result.operation, TrimOperation):
        raise TypeError("Invalid operation")

    if not isinstance(result.status, ExecutionStatus):
        raise TypeError("Invalid execution status")

    user_id = normalize_user_id(result.user_id)

    started_at = normalize_timestamp(result.started_at)
    completed_at = normalize_timestamp(result.completed_at)

    if completed_at < started_at:
        raise ValueError("Completion precedes start")

    validate_relationship_state(result.before)
    validate_relationship_state(result.after)

    if verified_at is not None:

        verified_at = normalize_timestamp(verified_at)

        if verified_at < started_at:
            raise ValueError("Verification precedes start")

        if verified_at > completed_at:
            raise ValueError("Verification follows completion")

    if result.status == ExecutionStatus.COMPLETED:

        if result.before is None or result.after is None:
            raise ValueError(
                "Completed actions require before and after evidence"
            )

        if not target_exists(result.before, result.operation):
            raise ValueError(
                "Target relationship was already absent"
            )

        if target_exists(result.after, result.operation):
            raise ValueError(
                "Target relationship remains present"
            )

        if verified_at is None:
            raise ValueError(
                "Completed actions require verification timestamp"
            )

    if result.status == ExecutionStatus.ALREADY_ABSENT:

        if result.before is None:
            raise ValueError("Relationship evidence required")

        if target_exists(result.before, result.operation):
            raise ValueError("Target relationship is present")

        if verified_at is None:
            raise ValueError("Verification timestamp required")

    if manifest_fingerprint is not None:

        if not isinstance(manifest_fingerprint, str):
            raise TypeError("Fingerprint must be a string")

        manifest_fingerprint = manifest_fingerprint.strip()

        if not manifest_fingerprint:
            raise ValueError("Fingerprint cannot be empty")

    before = result.before
    after = result.after

    conn = get_connection()

    try:

        with conn:

            cursor = conn.execute(
                """
                INSERT INTO relationship_action_history (
                    user_id,
                    operation,
                    execution_source,
                    status,
                    following_before,
                    followed_by_before,
                    following_after,
                    followed_by_after,
                    manifest_fingerprint,
                    started_at,
                    completed_at,
                    verified_at,
                    message
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    result.operation.value,
                    source.value,
                    result.status.value,
                    int(before.following) if before else None,
                    int(before.followed_by) if before else None,
                    int(after.following) if after else None,
                    int(after.followed_by) if after else None,
                    manifest_fingerprint,
                    started_at,
                    completed_at,
                    verified_at,
                    result.message,
                ),
            )

            action_id = cursor.lastrowid

        return action_id

    finally:

        conn.close()


def get_action_history(
        user_id: str | None = None,
        operation: TrimOperation | None = None,
        limit: int = 100,
) -> list[dict]:

    """Retrieve recorded actions, newest first."""

    if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit < 1
    ):
        raise ValueError("Limit must be a positive integer")

    conditions = []
    parameters = []

    if user_id is not None:

        conditions.append("h.user_id = ?")
        parameters.append(normalize_user_id(user_id))

    if operation is not None:

        if not isinstance(operation, TrimOperation):
            raise TypeError("Invalid operation")

        conditions.append("h.operation = ?")
        parameters.append(operation.value)

    where_clause = ""

    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)

    parameters.append(limit)

    conn = get_connection()

    try:

        rows = conn.execute(
            f"""
            SELECT
                h.*,
                u.username
            FROM relationship_action_history h
            JOIN users u
                ON h.user_id = u.user_id
            {where_clause}
            ORDER BY
                julianday(h.completed_at) DESC,
                h.action_id DESC
            LIMIT ?
            """,
            parameters,
        ).fetchall()

        return [dict(row) for row in rows]

    finally:

        conn.close()


def get_action(action_id: int) -> dict | None:

    """Retrieve one action by its persistent ID."""

    if (
            isinstance(action_id, bool)
            or not isinstance(action_id, int)
            or action_id < 1
    ):
        raise ValueError("Invalid action ID")

    conn = get_connection()

    try:

        row = conn.execute(
            """
            SELECT
                h.*,
                u.username
            FROM relationship_action_history h
            JOIN users u
                ON h.user_id = u.user_id
            WHERE h.action_id = ?
            """,
            (action_id,),
        ).fetchone()

        return dict(row) if row else None

    finally:

        conn.close()
