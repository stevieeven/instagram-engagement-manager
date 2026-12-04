
import sqlite3


def upsert_user(
        conn: sqlite3.Connection,
        user_id: str,
        username: str,
        observed_at: str
) -> None:

    conn.execute("""
        INSERT INTO users (
            user_id,
            username,
            first_seen_at,
            last_seen_at
        )
        VALUES (?, ?, ?, ?)

        ON CONFLICT(user_id) DO UPDATE SET
            username = excluded.username,
            last_seen_at = excluded.last_seen_at

    """, (
        user_id,
        username,
        observed_at,
        observed_at
    ))


def upsert_engagement(
        conn: sqlite3.Connection,
        user_id: str,
        media_id: str,
        engagement_type: str,
        observed_at: str,
        source_event_id: str | None = None,
        engaged_at: str | None = None
) -> None:

    conn.execute("""
        INSERT INTO engagement_events (
            user_id,
            media_id,
            engagement_type,
            source_event_id,
            engaged_at,
            first_observed_at,
            last_observed_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)

        ON CONFLICT DO UPDATE SET
            last_observed_at =
                excluded.last_observed_at

    """, (
        user_id,
        media_id,
        engagement_type,
        source_event_id,
        engaged_at,
        observed_at,
        observed_at
    ))
