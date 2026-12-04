
import json
import sqlite3

import pytest

from src import database
from src.export_ingestion import ingest_export
from src.repository import upsert_user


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


def follower_record(username):

    return {
        "title": "",
        "media_list_data": [],
        "string_list_data": [
            {
                "href": (
                    f"https://www.instagram.com/{username}/"
                ),
                "value": username,
                "timestamp": 1760000000
            }
        ]
    }


def following_record(username):

    return {
        "title": username,
        "string_list_data": [
            {
                "href": (
                    f"https://www.instagram.com/{username}/"
                ),
                "timestamp": 1760000000
            }
        ]
    }


def write_json(path, payload):

    path.write_text(
        json.dumps(payload),
        encoding="utf-8"
    )


@pytest.fixture
def export_root(tmp_path):

    root = tmp_path / "export"

    root.mkdir()

    write_json(
        root / "followers_1.json",
        [
            follower_record("alice"),
            follower_record("bob")
        ]
    )

    write_json(
        root / "following.json",
        {
            "relationships_following": [
                following_record("alice"),
                following_record("charlie")
            ]
        }
    )

    return root


def get_counts(conn):

    batches = conn.execute("""
        SELECT COUNT(*)
        FROM export_batches
    """).fetchone()[0]

    relationships = conn.execute("""
        SELECT COUNT(*)
        FROM export_relationships
    """).fetchone()[0]

    return batches, relationships


def test_successful_ingestion(conn, export_root):

    inserted = ingest_export(export_root)

    assert inserted == 4
    assert get_counts(conn) == (1, 4)

    batch = conn.execute("""
        SELECT *
        FROM export_batches
    """).fetchone()

    assert batch["status"] == "SUCCESS"
    assert batch["follower_count"] == 2
    assert batch["following_count"] == 2
    assert len(batch["source_checksum"]) == 64

    records = conn.execute("""
        SELECT username, relationship_type
        FROM export_relationships
    """).fetchall()

    actual = {
        (row["username"], row["relationship_type"])
        for row in records
    }

    assert actual == {
        ("alice", "follower"),
        ("bob", "follower"),
        ("alice", "following"),
        ("charlie", "following")
    }


def test_idempotent_ingestion(conn, export_root):

    first = ingest_export(export_root)
    second = ingest_export(export_root)

    assert first == 4
    assert second == 0

    assert get_counts(conn) == (1, 4)


def test_changed_source_creates_new_batch(
        conn,
        export_root
):

    ingest_export(export_root)

    write_json(
        export_root / "followers_1.json",
        [
            follower_record("alice"),
            follower_record("bob"),
            follower_record("david")
        ]
    )

    inserted = ingest_export(export_root)

    assert inserted == 5

    assert get_counts(conn) == (2, 9)

    batches = conn.execute("""
        SELECT follower_count, following_count
        FROM export_batches
        ORDER BY batch_id
    """).fetchall()

    assert [
               tuple(row) for row in batches
           ] == [
               (2, 2),
               (3, 2)
           ]


def test_duplicate_relationships_rejected(
        conn,
        export_root
):

    write_json(
        export_root / "followers_1.json",
        [
            follower_record("alice"),
            follower_record("Alice")
        ]
    )

    with pytest.raises(
            ValueError,
            match="Duplicate relationships"
    ):

        ingest_export(export_root)

    assert get_counts(conn) == (0, 0)


def test_missing_source_file(conn, export_root):

    (export_root / "following.json").unlink()

    with pytest.raises(FileNotFoundError):

        ingest_export(export_root)

    assert get_counts(conn) == (0, 0)


def test_transactional_rollback(conn, export_root):

    with conn:

        conn.execute("""
            CREATE TRIGGER simulate_insert_failure

            BEFORE INSERT ON export_relationships

            WHEN NEW.username = 'bob'

            BEGIN

                SELECT RAISE(
                    ABORT,
                    'Simulated ingestion failure'
                );

            END
        """)

    with pytest.raises(
            sqlite3.IntegrityError,
            match="Simulated ingestion failure"
    ):

        ingest_export(export_root)

    assert get_counts(conn) == (0, 0)

    # Remove the simulated failure and retry.
    with conn:

        conn.execute("""
            DROP TRIGGER simulate_insert_failure
        """)

    assert ingest_export(export_root) == 4

    assert get_counts(conn) == (1, 4)


def test_api_data_preserved(conn, export_root):

    observed_at = "2026-12-04T12:00:00+00:00"

    with conn:

        upsert_user(
            conn,
            user_id="100",
            username="alice",
            observed_at=observed_at
        )

        conn.execute("""
            INSERT INTO followers (
                user_id,
                first_seen_at,
                last_seen_at,
                is_current
            )
            VALUES (?, ?, ?, ?)
        """, (
            "100",
            observed_at,
            observed_at,
            1
        ))

    users_before = [
        tuple(row)
        for row in conn.execute("""
            SELECT * FROM users
        """).fetchall()
    ]

    followers_before = [
        tuple(row)
        for row in conn.execute("""
            SELECT * FROM followers
        """).fetchall()
    ]

    ingest_export(export_root)

    users_after = [
        tuple(row)
        for row in conn.execute("""
            SELECT * FROM users
        """).fetchall()
    ]

    followers_after = [
        tuple(row)
        for row in conn.execute("""
            SELECT * FROM followers
        """).fetchall()
    ]

    assert users_before == users_after
    assert followers_before == followers_after

    assert get_counts(conn) == (1, 4)
