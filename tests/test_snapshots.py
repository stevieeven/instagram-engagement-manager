
import pytest

from src import database
from src.snapshots import persist_follower_snapshot


@pytest.fixture
def conn(tmp_path, monkeypatch):

    test_db = tmp_path / "test_snapshots.db"

    monkeypatch.setattr(
        database,
        "DB_PATH",
        test_db
    )

    database.initialize_database()

    connection = database.get_connection()

    yield connection

    connection.close()


def current_followers(conn):

    rows = conn.execute("""
        SELECT user_id
        FROM followers
        WHERE is_current = 1
    """).fetchall()

    return {row["user_id"] for row in rows}


def test_complete_snapshot(conn):

    with conn:

        snapshot_id = persist_follower_snapshot(
            conn,
            followers={
                "100": "user_a",
                "200": "user_b"
            },
            expected_count=2,
            extraction_complete=True
        )

    snapshot = conn.execute("""
        SELECT *
        FROM follower_snapshots
        WHERE snapshot_id = ?
    """, (snapshot_id,)).fetchone()

    assert snapshot["status"] == "SUCCESS"
    assert snapshot["is_complete"] == 1
    assert snapshot["retrieved_count"] == 2

    assert current_followers(conn) == {
        "100", "200"
    }


def test_partial_snapshot_preserves_followers(conn):

    with conn:

        persist_follower_snapshot(
            conn,
            followers={
                "100": "user_a",
                "200": "user_b"
            },
            expected_count=2,
            extraction_complete=True
        )

        persist_follower_snapshot(
            conn,
            followers={
                "100": "user_a"
            },
            expected_count=2,
            extraction_complete=False
        )

    assert current_followers(conn) == {
        "100", "200"
    }


def test_complete_snapshot_reconciles_followers(conn):

    with conn:

        persist_follower_snapshot(
            conn,
            followers={
                "100": "user_a",
                "200": "user_b"
            },
            expected_count=2,
            extraction_complete=True
        )

        persist_follower_snapshot(
            conn,
            followers={
                "100": "user_a",
                "300": "user_c"
            },
            expected_count=2,
            extraction_complete=True
        )

    assert current_followers(conn) == {
        "100", "300"
    }

    removed = conn.execute("""
        SELECT is_current
        FROM followers
        WHERE user_id = '200'
    """).fetchone()

    assert removed["is_current"] == 0

    # Historical membership remains intact
    member_count = conn.execute("""
        SELECT COUNT(*)
        FROM follower_snapshot_members
    """).fetchone()[0]

    assert member_count == 4


def test_count_mismatch_blocks_reconciliation(conn):

    with conn:

        persist_follower_snapshot(
            conn,
            followers={
                "100": "user_a",
                "200": "user_b"
            },
            expected_count=2,
            extraction_complete=True
        )

        snapshot_id = persist_follower_snapshot(
            conn,
            followers={
                "100": "user_a"
            },
            expected_count=2,
            extraction_complete=True
        )

    snapshot = conn.execute("""
        SELECT *
        FROM follower_snapshots
        WHERE snapshot_id = ?
    """, (snapshot_id,)).fetchone()

    assert snapshot["status"] == "PARTIAL"
    assert snapshot["is_complete"] == 0

    assert current_followers(conn) == {
        "100", "200"
    }
