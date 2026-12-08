from src.database import get_connection


def set_whitelist_status(
        user_id: str,
        is_whitelisted: bool,
) -> None:
    """
    Persist an account's whitelist status.

    Only existing follower records can be updated.
    """

    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("A valid user ID is required.")

    if not isinstance(is_whitelisted, bool):
        raise TypeError("Whitelist status must be a boolean.")

    conn = get_connection()

    try:

        with conn:

            cursor = conn.execute(
                """
                UPDATE followers
                SET is_whitelisted = ?
                WHERE user_id = ?
                """,
                (
                    int(is_whitelisted),
                    user_id,
                ),
            )

            if cursor.rowcount != 1:
                raise ValueError(
                    f"Follower not found: {user_id}"
                )

    finally:

        conn.close()


def add_to_whitelist(user_id: str) -> None:
    """
    Protect an existing follower.
    """

    set_whitelist_status(user_id, True)


def remove_from_whitelist(user_id: str) -> None:
    """
    Remove explicit protection from a follower.
    """

    set_whitelist_status(user_id, False)


def get_whitelisted_accounts() -> list[dict]:
    """
    Retrieve all explicitly protected accounts.
    """

    conn = get_connection()

    try:

        rows = conn.execute(
            """
            SELECT
                u.user_id,
                u.username,
                f.first_seen_at,
                f.last_seen_at,
                f.is_current,
                f.is_whitelisted

            FROM followers f

            JOIN users u
                ON f.user_id = u.user_id

            WHERE f.is_whitelisted = 1

            ORDER BY u.username COLLATE NOCASE
            """
        ).fetchall()

        return [dict(row) for row in rows]

    finally:

        conn.close()