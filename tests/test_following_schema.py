import sqlite3

import pytest

from src import database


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


def test_following_tables_exist(conn):

    tables = {
        row[0]
        for row in conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            """
        )
    }

    assert {
        "following",
        "following_snapshots",
        "following_snapshot_members",
    }.issubset(tables)


def test_following_tables_initially_empty(conn):

    for table in (
            "following",
            "following_snapshots",
            "following_snapshot_members",
    ):

        count = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

        assert count == 0


def test_following_requires_valid_user(conn):

    with pytest.raises(sqlite3.IntegrityError):

        conn.execute(
            """
            INSERT INTO following (
                user_id,
                first_seen_at,
                last_seen_at
            )
            VALUES (?, ?, ?)
            """,
            ("missing_user", "2026-12-10", "2026-12-10"),
        )


def test_invalid_snapshot_status(conn):

    with pytest.raises(sqlite3.IntegrityError):

        conn.execute(
            """
            INSERT INTO following_snapshots (
                started_at,
                status
            )
            VALUES (?, ?)
            """,
            ("2026-12-10", "INVALID"),
        )


def test_partial_snapshot_cannot_be_complete(conn):

    with pytest.raises(sqlite3.IntegrityError):

        conn.execute(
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
            ("2026-12-10", 100, 90, "PARTIAL", 1),
        )


def test_complete_snapshot_requires_matching_counts(conn):

    with pytest.raises(sqlite3.IntegrityError):

        conn.execute(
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
            ("2026-12-10", 100, 90, "SUCCESS", 1),
        )


def test_valid_complete_snapshot(conn):

    conn.execute(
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
        ("2026-12-10", 100, 100, "SUCCESS", 1),
    )

    row = conn.execute(
        """
        SELECT is_complete
        FROM following_snapshots
        """
    ).fetchone()

    assert row[0] == 1


def test_valid_partial_snapshot(conn):

    conn.execute(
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
        ("2026-12-10", 100, 90, "PARTIAL", 0),
    )

    row = conn.execute(
        """
        SELECT status, is_complete
        FROM following_snapshots
        """
    ).fetchone()

    assert row[0] == "PARTIAL"
    assert row[1] == 0


def test_schema_initialization_idempotent(conn):

    database.initialize_database()

    assert conn.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0] == "ok"

    assert not conn.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()