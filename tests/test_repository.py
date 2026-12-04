
import pytest

from src import database
from src.repository import (
    upsert_user,
    upsert_engagement
)


@pytest.fixture
def conn(tmp_path, monkeypatch):

    test_db = tmp_path / "test_instagram.db"

    monkeypatch.setattr(
        database,
        "DB_PATH",
        test_db
    )

    database.initialize_database()

    connection = database.get_connection()

    yield connection

    connection.close()


def test_engagement_upsert_idempotency(conn):

    first_observed = "2026-12-04T12:00:00+00:00"
    last_observed = "2026-12-04T13:00:00+00:00"

    with conn:

        upsert_user(
            conn,
            user_id="100",
            username="test_user",
            observed_at=first_observed
        )

        conn.execute("""
            INSERT INTO media (
                media_id,
                media_type,
                published_at,
                last_collected_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            "200",
            "post",
            first_observed,
            first_observed
        ))

        # Initial ingestion
        upsert_engagement(
            conn=conn,
            user_id="100",
            media_id="200",
            engagement_type="post_like",
            observed_at=first_observed
        )

        # Repeated ingestion of the same like
        upsert_engagement(
            conn=conn,
            user_id="100",
            media_id="200",
            engagement_type="post_like",
            observed_at=last_observed
        )

    records = conn.execute("""
        SELECT *
        FROM engagement_events
    """).fetchall()

    assert len(records) == 1

    event = records[0]

    assert event["user_id"] == "100"
    assert event["media_id"] == "200"

    assert event["first_observed_at"] == first_observed
    assert event["last_observed_at"] == last_observed

    assert event["engaged_at"] is None
