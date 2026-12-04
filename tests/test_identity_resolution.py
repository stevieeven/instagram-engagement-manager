
import sqlite3

import pytest

from src import database
from src.identity_resolution import resolve_identities
from src.repository import upsert_user


OBSERVED_AT = "2026-12-04T12:00:00+00:00"


@pytest.fixture
def conn(tmp_path, monkeypatch):

    monkeypatch.setattr(
        database,
        "DB_PATH",
        tmp_path / "test_instagram.db"
    )

    database.initialize_database()

    connection = database.get_connection()

    yield connection

    connection.close()


@pytest.fixture
def batch_id(conn):

    with conn:

        cursor = conn.execute("""
            INSERT INTO export_batches (
                source,
                source_checksum,
                imported_at,
                follower_count,
                following_count,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            "test_export",
            "test_checksum",
            OBSERVED_AT,
            3,
            1,
            "SUCCESS"
        ))

        batch_id = cursor.lastrowid

        relationships = [
            ("alice", "follower"),
            ("bob", "follower"),
            ("charlie", "follower"),
            ("alice", "following")
        ]

        conn.executemany("""
            INSERT INTO export_relationships (
                batch_id,
                username,
                relationship_type,
                relationship_at,
                profile_url,
                source_file
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, [
            (
                batch_id,
                username,
                relationship_type,
                OBSERVED_AT,
                f"https://www.instagram.com/{username}/",
                "test_export.json"
            )
            for username, relationship_type
            in relationships
        ])

    return batch_id


def add_user(conn, user_id, username):

    with conn:

        upsert_user(
            conn,
            user_id=user_id,
            username=username,
            observed_at=OBSERVED_AT
        )


def get_mapping(conn, batch_id, username):

    return conn.execute("""
        SELECT *
        FROM identity_mappings
        WHERE batch_id = ?
          AND export_username = ?
    """, (
        batch_id,
        username
    )).fetchone()


def get_mapping_count(conn, batch_id):

    return conn.execute("""
        SELECT COUNT(*)
        FROM identity_mappings
        WHERE batch_id = ?
    """, (batch_id,)).fetchone()[0]


def test_successful_resolution(conn, batch_id):

    add_user(conn, "100", "alice")

    resolved = resolve_identities(batch_id)

    assert resolved == 3
    assert get_mapping_count(conn, batch_id) == 3

    alice = get_mapping(conn, batch_id, "alice")
    bob = get_mapping(conn, batch_id, "bob")
    charlie = get_mapping(conn, batch_id, "charlie")

    assert alice["resolution_status"] == "MATCHED"
    assert alice["user_id"] == "100"
    assert alice["candidate_count"] == 1

    assert bob["resolution_status"] == "UNMATCHED"
    assert bob["user_id"] is None
    assert bob["candidate_count"] == 0

    assert charlie["resolution_status"] == "UNMATCHED"

    # Validate exact source-to-target key equality.

    source_keys = {
        row[0]
        for row in conn.execute("""
            SELECT DISTINCT LOWER(TRIM(username))
            FROM export_relationships
            WHERE batch_id = ?
        """, (batch_id,))
    }

    target_keys = {
        row[0]
        for row in conn.execute("""
            SELECT export_username
            FROM identity_mappings
            WHERE batch_id = ?
        """, (batch_id,))
    }

    assert source_keys == target_keys


def test_idempotent_resolution(conn, batch_id):

    add_user(conn, "100", "alice")

    assert resolve_identities(batch_id) == 3

    original = get_mapping(conn, batch_id, "alice")

    assert resolve_identities(batch_id) == 3

    repeated = get_mapping(conn, batch_id, "alice")

    assert get_mapping_count(conn, batch_id) == 3

    assert original["mapping_id"] == repeated["mapping_id"]
    assert original["user_id"] == repeated["user_id"]

    assert (
            original["resolution_status"]
            == repeated["resolution_status"]
    )


def test_username_normalization(conn, batch_id):

    add_user(conn, "100", "  ALICE  ")

    resolve_identities(batch_id)

    mapping = get_mapping(conn, batch_id, "alice")

    assert mapping["resolution_status"] == "MATCHED"
    assert mapping["user_id"] == "100"
    assert mapping["candidate_count"] == 1


def test_ambiguous_identity(conn, batch_id):

    add_user(conn, "100", "alice")
    add_user(conn, "200", "ALICE")

    resolve_identities(batch_id)

    mapping = get_mapping(conn, batch_id, "alice")

    assert mapping["resolution_status"] == "AMBIGUOUS"
    assert mapping["user_id"] is None
    assert mapping["candidate_count"] == 2


def test_progressive_enrichment(conn, batch_id):

    resolve_identities(batch_id)

    original = get_mapping(conn, batch_id, "bob")

    assert original["resolution_status"] == "UNMATCHED"

    add_user(conn, "200", "bob")

    resolve_identities(batch_id)

    enriched = get_mapping(conn, batch_id, "bob")

    assert enriched["resolution_status"] == "MATCHED"
    assert enriched["user_id"] == "200"
    assert enriched["candidate_count"] == 1

    assert original["mapping_id"] == enriched["mapping_id"]

    assert get_mapping_count(conn, batch_id) == 3


def test_username_change(conn, batch_id):

    add_user(conn, "100", "alice")

    resolve_identities(batch_id)

    original = get_mapping(conn, batch_id, "alice")

    assert original["resolution_status"] == "MATCHED"

    # Simulate an account changing its username.

    add_user(conn, "100", "alice_new")

    resolve_identities(batch_id)

    updated = get_mapping(conn, batch_id, "alice")

    assert updated["resolution_status"] == "UNMATCHED"
    assert updated["user_id"] is None
    assert updated["candidate_count"] == 0

    assert original["mapping_id"] == updated["mapping_id"]


def test_invalid_batch(conn):

    with pytest.raises(
            ValueError,
            match="No eligible export batch found"
    ):

        resolve_identities(batch_id=999)


def test_transactional_rollback(conn, batch_id):

    resolve_identities(batch_id)

    before = [
        tuple(row)
        for row in conn.execute("""
            SELECT *
            FROM identity_mappings
            WHERE batch_id = ?
            ORDER BY mapping_id
        """, (batch_id,))
    ]

    add_user(conn, "100", "alice")
    add_user(conn, "200", "bob")

    # Force a failure after resolution has started.

    with conn:

        conn.execute("""
            CREATE TRIGGER simulate_resolution_failure

            BEFORE UPDATE ON identity_mappings

            WHEN NEW.export_username = 'bob'

            BEGIN

                SELECT RAISE(
                    ABORT,
                    'Simulated resolution failure'
                );

            END
        """)

    with pytest.raises(
            sqlite3.IntegrityError,
            match="Simulated resolution failure"
    ):

        resolve_identities(batch_id)

    after = [
        tuple(row)
        for row in conn.execute("""
            SELECT *
            FROM identity_mappings
            WHERE batch_id = ?
            ORDER BY mapping_id
        """, (batch_id,))
    ]

    assert before == after

    # Remove the failure condition and retry.

    with conn:

        conn.execute("""
            DROP TRIGGER simulate_resolution_failure
        """)

    assert resolve_identities(batch_id) == 3

    alice = get_mapping(conn, batch_id, "alice")
    bob = get_mapping(conn, batch_id, "bob")

    assert alice["resolution_status"] == "MATCHED"
    assert bob["resolution_status"] == "MATCHED"

    assert get_mapping_count(conn, batch_id) == 3
