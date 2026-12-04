
import pytest

from src import database
from src.repository import upsert_user, upsert_engagement
from src.identity_resolution import resolve_identities


OBSERVED_AT = "2026-12-04T12:00:00+00:00"
PUBLISHED_AT = "2026-11-01T12:00:00+00:00"
ENGAGED_AT = "2026-11-02T12:00:00+00:00"


@pytest.fixture
def conn(tmp_path, monkeypatch):

    monkeypatch.setattr(
        database,
        "DB_PATH",
        tmp_path / "test_analytics.db"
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
            "analytics_test_checksum",
            OBSERVED_AT,
            3,
            2,
            "SUCCESS"
        ))

        batch_id = cursor.lastrowid

        relationships = [
            ("alice", "follower"),
            ("alice", "following"),
            ("bob", "follower"),
            ("charlie", "follower"),
            ("david", "following")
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

        # Alice and Bob can be resolved.
        # Charlie and David remain unresolved.
        # Eve has engagement but is not in the export.

        users = [
            ("100", "alice"),
            ("200", "bob"),
            ("500", "eve")
        ]

        for user_id, username in users:

            upsert_user(
                conn,
                user_id=user_id,
                username=username,
                observed_at=OBSERVED_AT
            )

        media = [
            ("1000", "post"),
            ("2000", "story")
        ]

        conn.executemany("""
            INSERT INTO media (
                media_id,
                media_type,
                published_at,
                last_collected_at
            )
            VALUES (?, ?, ?, ?)
        """, [
            (
                media_id,
                media_type,
                PUBLISHED_AT,
                OBSERVED_AT
            )
            for media_id, media_type in media
        ])

        # Alice: three engagements across two media.

        upsert_engagement(
            conn,
            user_id="100",
            media_id="1000",
            engagement_type="post_like",
            observed_at=OBSERVED_AT
        )

        upsert_engagement(
            conn,
            user_id="100",
            media_id="1000",
            engagement_type="post_comment",
            observed_at=OBSERVED_AT,
            source_event_id="comment_1",
            engaged_at=ENGAGED_AT
        )

        upsert_engagement(
            conn,
            user_id="100",
            media_id="2000",
            engagement_type="story_like",
            observed_at=OBSERVED_AT
        )

        # Eve: engagement outside the exported population.

        upsert_engagement(
            conn,
            user_id="500",
            media_id="1000",
            engagement_type="post_like",
            observed_at=OBSERVED_AT
        )

    resolve_identities(batch_id)

    return batch_id


def get_relationship(conn, batch_id, username):

    return conn.execute("""
        SELECT *
        FROM v_unified_relationships
        WHERE batch_id = ?
          AND username = ?
    """, (batch_id, username)).fetchone()


def get_engagement(conn, batch_id, username):

    return conn.execute("""
        SELECT *
        FROM v_unified_engagement
        WHERE batch_id = ?
          AND username = ?
    """, (batch_id, username)).fetchone()


def test_relationship_aggregation(conn, batch_id):

    alice = get_relationship(conn, batch_id, "alice")
    bob = get_relationship(conn, batch_id, "bob")
    david = get_relationship(conn, batch_id, "david")

    assert alice["is_follower"] == 1
    assert alice["is_following"] == 1
    assert alice["is_mutual"] == 1
    assert alice["relationship_status"] == "MUTUAL"

    assert bob["is_follower"] == 1
    assert bob["is_following"] == 0
    assert bob["relationship_status"] == "FOLLOWER_ONLY"

    assert david["is_follower"] == 0
    assert david["is_following"] == 1
    assert david["relationship_status"] == "FOLLOWING_ONLY"


def test_relationship_cardinality(conn, batch_id):

    summary = conn.execute("""
        SELECT
            COUNT(*) AS total,
            COUNT(DISTINCT username) AS unique_users,
            SUM(is_follower) AS followers,
            SUM(is_following) AS following,
            SUM(is_mutual) AS mutual
        FROM v_unified_relationships
        WHERE batch_id = ?
    """, (batch_id,)).fetchone()

    assert summary["total"] == 4
    assert summary["unique_users"] == 4
    assert summary["followers"] == 3
    assert summary["following"] == 2
    assert summary["mutual"] == 1


def test_engagement_aggregation(conn, batch_id):

    alice = conn.execute("""
        SELECT *
        FROM v_engagement_summary
        WHERE user_id = '100'
    """).fetchone()

    assert alice["total_engagements"] == 3
    assert alice["post_likes"] == 1
    assert alice["post_comments"] == 1
    assert alice["story_likes"] == 1
    assert alice["story_replies"] == 0
    assert alice["unique_media_engaged"] == 2


def test_temporal_semantics(conn, batch_id):

    alice = conn.execute("""
        SELECT *
        FROM v_engagement_summary
        WHERE user_id = '100'
    """).fetchone()

    assert alice["timestamped_engagements"] == 1
    assert alice["untimestamped_engagements"] == 2

    assert (
            alice["last_known_engagement_at"]
            == ENGAGED_AT
    )

    assert (
            alice["first_observed_engagement"]
            == OBSERVED_AT
    )

    assert (
            alice["last_observed_engagement"]
            == OBSERVED_AT
    )

    assert (
            alice["last_known_engagement_at"]
            != alice["last_observed_engagement"]
    )


def test_unified_cardinality(conn, batch_id):

    source = conn.execute("""
        SELECT username
        FROM v_unified_relationships
        WHERE batch_id = ?
    """, (batch_id,)).fetchall()

    target = conn.execute("""
        SELECT username
        FROM v_unified_engagement
        WHERE batch_id = ?
    """, (batch_id,)).fetchall()

    assert len(source) == 4
    assert len(target) == 4

    assert (
            {row["username"] for row in source}
            == {row["username"] for row in target}
    )


def test_null_vs_zero(conn, batch_id):

    bob = get_engagement(conn, batch_id, "bob")

    charlie = get_engagement(
        conn, batch_id, "charlie"
    )

    metrics = [
        "total_engagements",
        "post_likes",
        "post_comments",
        "story_likes",
        "story_replies",
        "unique_media_engaged",
        "timestamped_engagements",
        "untimestamped_engagements"
    ]

    assert bob["identity_status"] == "MATCHED"
    assert charlie["identity_status"] == "UNMATCHED"

    for metric in metrics:

        assert bob[metric] == 0
        assert charlie[metric] is None


def test_evidence_classification(conn, batch_id):

    alice = get_engagement(conn, batch_id, "alice")
    bob = get_engagement(conn, batch_id, "bob")
    charlie = get_engagement(conn, batch_id, "charlie")
    david = get_engagement(conn, batch_id, "david")

    assert (
            alice["engagement_evidence_status"]
            == "ENGAGEMENT_OBSERVED"
    )

    assert (
            bob["engagement_evidence_status"]
            == "NO_ENGAGEMENT_OBSERVED"
    )

    assert (
            charlie["engagement_evidence_status"]
            == "IDENTITY_UNRESOLVED"
    )

    assert (
            david["engagement_evidence_status"]
            == "IDENTITY_UNRESOLVED"
    )


def test_source_reconciliation(conn, batch_id):

    raw_count = conn.execute("""
        SELECT COUNT(*)
        FROM engagement_events
    """).fetchone()[0]

    aggregated_count = conn.execute("""
        SELECT SUM(total_engagements)
        FROM v_engagement_summary
    """).fetchone()[0]

    unified_count = conn.execute("""
        SELECT SUM(total_engagements)
        FROM v_unified_engagement
        WHERE batch_id = ?
    """, (batch_id,)).fetchone()[0]

    assert raw_count == 4
    assert aggregated_count == raw_count

    # Eve is outside the exported population.
    # Her engagement must not appear in the unified view.

    assert unified_count == 3
    assert raw_count - unified_count == 1
