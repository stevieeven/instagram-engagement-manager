from src.database import get_connection


def set_following_whitelist_status(user_id: str, is_whitelisted: bool) -> None:
    """Persist protection for an existing following record."""
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("A valid user ID is required.")
    if not isinstance(is_whitelisted, bool):
        raise TypeError("Whitelist status must be a boolean.")

    conn = get_connection()
    try:
        with conn:
            cursor = conn.execute(
                """UPDATE following SET is_whitelisted = ? WHERE user_id = ?""",
                (int(is_whitelisted), user_id),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"Following account not found: {user_id}")
    finally:
        conn.close()


def add_to_following_whitelist(user_id: str) -> None:
    """Protect an existing following account."""
    set_following_whitelist_status(user_id, True)


def remove_from_following_whitelist(user_id: str) -> None:
    """Remove explicit following protection."""
    set_following_whitelist_status(user_id, False)


def get_following_whitelisted_accounts() -> list[dict]:
    """Retrieve protected following records, including historical records."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT u.user_id, u.username, f.first_seen_at, f.last_seen_at,
                   f.is_current, f.is_whitelisted
            FROM following f
            JOIN users u ON f.user_id = u.user_id
            WHERE f.is_whitelisted = 1
            ORDER BY u.username COLLATE NOCASE
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
