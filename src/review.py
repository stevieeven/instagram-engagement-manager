from datetime import datetime, timezone
from enum import Enum

from src.database import get_connection


class ReviewDecision(str, Enum):

    PENDING = "PENDING"
    KEEP = "KEEP"
    REMOVE_CANDIDATE = "REMOVE_CANDIDATE"
    DEFERRED = "DEFERRED"


def save_review_decision(
        user_id: str,
        decision: ReviewDecision | str,
        notes: str = "",
) -> None:
    """
    Persist a manual audience review decision.
    """

    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("A valid user ID is required.")

    decision = ReviewDecision(decision)

    if not isinstance(notes, str):
        raise TypeError("Review notes must be a string.")

    timestamp = datetime.now(timezone.utc).isoformat()

    conn = get_connection()

    try:

        with conn:

            follower = conn.execute(
                """
                SELECT user_id
                FROM followers
                WHERE user_id = ?
                """,
                (user_id,),
            ).fetchone()

            if follower is None:
                raise ValueError(
                    f"Follower not found: {user_id}"
                )

            conn.execute(
                """
                INSERT INTO review_decisions (
                    user_id,
                    decision,
                    notes,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?)

                ON CONFLICT(user_id) DO UPDATE SET
                    decision = excluded.decision,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (
                    user_id,
                    decision.value,
                    notes.strip(),
                    timestamp,
                    timestamp,
                ),
            )

    finally:

        conn.close()


def get_review_decision(user_id: str) -> dict:
    """
    Retrieve a saved decision or the implicit pending state.
    """

    conn = get_connection()

    try:

        row = conn.execute(
            """
            SELECT
                user_id,
                decision,
                notes,
                created_at,
                updated_at

            FROM review_decisions

            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        if row is None:

            return {
                "user_id": user_id,
                "decision": ReviewDecision.PENDING.value,
                "notes": "",
                "created_at": None,
                "updated_at": None,
            }

        return dict(row)

    finally:

        conn.close()


def get_review_decisions() -> list[dict]:
    """
    Retrieve all explicitly saved review decisions.
    """

    conn = get_connection()

    try:

        rows = conn.execute(
            """
            SELECT
                r.user_id,
                u.username,
                r.decision,
                r.notes,
                r.created_at,
                r.updated_at

            FROM review_decisions r

            JOIN users u
                ON r.user_id = u.user_id

            ORDER BY r.updated_at DESC
            """
        ).fetchall()

        return [dict(row) for row in rows]

    finally:

        conn.close()


def reset_review_decision(user_id: str) -> None:
    """
    Reset an account to its implicit pending state.
    """

    conn = get_connection()

    try:

        with conn:

            conn.execute(
                """
                DELETE FROM review_decisions
                WHERE user_id = ?
                """,
                (user_id,),
            )

    finally:

        conn.close()