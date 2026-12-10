import sqlite3

import pytest

from src import database

from src.following_snapshots import (
    persist_following_snapshot,
)


@pytest.fixture
def conn(tmp_path, monkeypatch):

    monkeypatch.setattr(
        database,
        "DB_PATH",
        tmp_path / "test_instagram.db",
        )

    database.initialize_database()

    connection = database.get_connection()

    try:
        yield connection

    finally:
        connection.close()


def test_persist_partial_snapshot(conn):

    with conn:

        snapshot_id = persist_following_snapshot(
            conn,
            {"100": "account_a", "200": "account_b"},
            expected_count=5,
        )

    snapshot = conn.execute(
        """
        SELECT *
        FROM following_snapshots
        WHERE snapshot_id = ?
        """,
        (snapshot_id,),
    ).fetchone()

    assert snapshot["retrieved_count"] == 2
    assert snapshot["expected_count"] == 5
    assert snapshot["status"] == "PARTIAL"
    assert snapshot["is_complete"] == 0


def test_shared_user_identity(conn):

    with conn:

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

    user = conn.execute(
        """
        SELECT username
        FROM users
        WHERE user_id = '100'
        """
    ).fetchone()

    assert user["username"] == "account_a"


def test_snapshot_membership(conn):

    with conn:

        snapshot_id = persist_following_snapshot(
            conn,
            {"100": "account_a", "200": "account_b"},
        )

    members = conn.execute(
        """
        SELECT user_id
        FROM following_snapshot_members
        WHERE snapshot_id = ?
        """,
        (snapshot_id,),
    ).fetchall()

    assert {row[0] for row in members} == {
        "100",
        "200",
    }


def test_relationship_upsert_idempotency(conn):

    with conn:

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

    count = conn.execute(
        "SELECT COUNT(*) FROM following"
    ).fetchone()[0]

    assert count == 1

    snapshots = conn.execute(
        "SELECT COUNT(*) FROM following_snapshots"
    ).fetchone()[0]

    assert snapshots == 2


def test_preserve_first_seen(conn):

    with conn:

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

        conn.execute(
            """
            UPDATE following
            SET first_seen_at = '2026-01-01'
            WHERE user_id = '100'
            """
        )

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

    row = conn.execute(
        """
        SELECT first_seen_at
        FROM following
        WHERE user_id = '100'
        """
    ).fetchone()

    assert row[0] == "2026-01-01"


def test_preserve_whitelist(conn):

    with conn:

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

        conn.execute(
            """
            UPDATE following
            SET is_whitelisted = 1
            WHERE user_id = '100'
            """
        )

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

    row = conn.execute(
        """
        SELECT is_whitelisted
        FROM following
        WHERE user_id = '100'
        """
    ).fetchone()

    assert row[0] == 1


def test_partial_snapshot_preserves_absent_accounts(conn):

    with conn:

        persist_following_snapshot(
            conn,
            {"100": "account_a", "200": "account_b"},
        )

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
            expected_count=2,
        )

    count = conn.execute(
        """
        SELECT COUNT(*)
        FROM following
        WHERE is_current = 1
        """
    ).fetchone()[0]

    assert count == 2


def test_complete_snapshot_deactivates_absent_accounts(conn):

    with conn:

        persist_following_snapshot(
            conn,
            {"100": "account_a", "200": "account_b"},
        )

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
            expected_count=1,
            extraction_complete=True,
        )

    row = conn.execute(
        """
        SELECT is_current
        FROM following
        WHERE user_id = '200'
        """
    ).fetchone()

    assert row[0] == 0


def test_matching_counts_do_not_prove_completeness(conn):

    with conn:

        snapshot_id = persist_following_snapshot(
            conn,
            {"100": "account_a"},
            expected_count=1,
            extraction_complete=False,
        )

    row = conn.execute(
        """
        SELECT status, is_complete
        FROM following_snapshots
        WHERE snapshot_id = ?
        """,
        (snapshot_id,),
    ).fetchone()

    assert row["status"] == "PARTIAL"
    assert row["is_complete"] == 0


def test_mismatched_counts_prevent_completeness(conn):

    with conn:

        snapshot_id = persist_following_snapshot(
            conn,
            {"100": "account_a"},
            expected_count=2,
            extraction_complete=True,
        )

    row = conn.execute(
        """
        SELECT is_complete
        FROM following_snapshots
        WHERE snapshot_id = ?
        """,
        (snapshot_id,),
    ).fetchone()

    assert row[0] == 0


def test_reactivate_observed_relationship(conn):

    with conn:

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

        conn.execute(
            """
            UPDATE following
            SET is_current = 0
            WHERE user_id = '100'
            """
        )

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

    row = conn.execute(
        """
        SELECT is_current
        FROM following
        WHERE user_id = '100'
        """
    ).fetchone()

    assert row[0] == 1


def test_empty_partial_snapshot(conn):

    with conn:

        persist_following_snapshot(
            conn,
            {"100": "account_a"},
        )

        persist_following_snapshot(
            conn,
            {},
            expected_count=1,
        )

    count = conn.execute(
        """
        SELECT COUNT(*)
        FROM following
        WHERE is_current = 1
        """
    ).fetchone()[0]

    assert count == 1


@pytest.mark.parametrize(
    "expected_count",
    [-1, True, 1.5],
)
def test_invalid_expected_count(conn, expected_count):

    with pytest.raises(ValueError):

        persist_following_snapshot(
            conn,
            {},
            expected_count=expected_count,
        )


def test_transaction_rollback(conn):

    with pytest.raises(sqlite3.IntegrityError):

        with conn:

            persist_following_snapshot(
                conn,
                {"100": "account_a"},
            )

            # Deliberately violate a foreign key.

            conn.execute(
                """
                INSERT INTO following (
                    user_id,
                    first_seen_at,
                    last_seen_at
                )
                VALUES (?, ?, ?)
                """,
                (
                    "missing_user",
                    "2026-12-10",
                    "2026-12-10",
                ),
            )

    for table in (
            "users",
            "following",
            "following_snapshots",
            "following_snapshot_members",
    ):

        count = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

        assert count == 0