import pytest

from src import database

from src.following_snapshots import (
    persist_following_snapshot,
)

from test_dashboard_data import (
    test_database,
    populated_database,
)


VIEW = "v_unified_live_relationships"


@pytest.fixture
def unified_database(populated_database):

    conn = database.get_connection()

    try:

        with conn:

            persist_following_snapshot(
                conn,
                following={
                    "200": "mutual_follower",
                    "500": "live_only_following",
                },
                expected_count=3,
                extraction_complete=False,
            )

        yield conn

    finally:

        conn.close()


def get_account(conn, user_id):

    row = conn.execute(
        f"""
        SELECT *
        FROM {VIEW}
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()

    assert row is not None

    return dict(row)


# --------------------------------------------------
# 1. Empty database
# --------------------------------------------------

def test_empty_database(test_database):

    conn = database.get_connection()

    try:

        count = conn.execute(
            f"SELECT COUNT(*) FROM {VIEW}"
        ).fetchone()[0]

        assert count == 0

    finally:

        conn.close()


# --------------------------------------------------
# 2. Observed mutual relationship
# --------------------------------------------------

def test_observed_mutual(unified_database):

    row = get_account(unified_database, "200")

    assert row["is_follower"] == 1
    assert row["is_following"] == 1
    assert row["is_mutual"] == 1

    assert row["is_observed_mutual"] == 1

    assert row["in_latest_follower_snapshot"] == 1
    assert row["in_latest_following_snapshot"] == 1

    assert row["follower_membership_status"] == "OBSERVED"
    assert row["following_membership_status"] == "OBSERVED"

    assert row["live_relationship_status"] == (
        "MUTUAL_OBSERVED"
    )


# --------------------------------------------------
# 3. Follower-only observation
# --------------------------------------------------

def test_follower_only_observed(unified_database):

    row = get_account(unified_database, "100")

    assert row["is_follower"] == 1

    assert row["is_following"] is None
    assert row["is_mutual"] is None

    assert row["export_is_following"] == 0

    assert row["in_latest_follower_snapshot"] == 1
    assert row["in_latest_following_snapshot"] == 0

    assert row["following_membership_status"] == "UNKNOWN"

    assert row["live_relationship_status"] == (
        "FOLLOWER_ONLY_OBSERVED"
    )


# --------------------------------------------------
# 4. Following-only observation
# --------------------------------------------------

def test_following_only_observed(unified_database):

    row = get_account(unified_database, "500")

    assert row["is_following"] == 1

    assert row["is_follower"] is None
    assert row["is_mutual"] is None

    assert row["in_latest_follower_snapshot"] == 0
    assert row["in_latest_following_snapshot"] == 1

    assert row["follower_membership_status"] == "UNKNOWN"

    assert row["live_relationship_status"] == (
        "FOLLOWING_ONLY_OBSERVED"
    )


# --------------------------------------------------
# 5. Historical relationship preservation
# --------------------------------------------------

def test_partial_snapshot_preserves_history(
        unified_database,
):

    row = get_account(unified_database, "300")

    assert row["export_is_follower"] == 1
    assert row["is_follower"] == 1

    assert row["in_latest_follower_snapshot"] == 0

    assert row["follower_membership_status"] == (
        "UNVERIFIED"
    )

    assert row["relationship_source"] == "EXPORT_ONLY"

    # Replace the latest following observation with
    # another partial snapshot.

    with unified_database:

        persist_following_snapshot(
            unified_database,
            following={
                "500": "live_only_following",
            },
            expected_count=3,
            extraction_complete=False,
        )

    mutual = get_account(unified_database, "200")

    assert mutual["is_following"] == 1

    assert mutual["following_membership_status"] == (
        "UNVERIFIED"
    )

    assert mutual["is_mutual"] == 1
    assert mutual["is_observed_mutual"] == 0


# --------------------------------------------------
# 6. Complete snapshot establishes absence
# --------------------------------------------------

def test_complete_snapshot_confirms_absence(
        unified_database,
):

    with unified_database:

        persist_following_snapshot(
            unified_database,
            following={
                "500": "live_only_following",
            },
            expected_count=1,
            extraction_complete=True,
        )

    row = get_account(unified_database, "200")

    assert row["export_is_following"] == 1

    assert row["is_follower"] == 1
    assert row["is_following"] == 0
    assert row["is_mutual"] == 0

    assert row["following_membership_status"] == (
        "CONFIRMED_ABSENT"
    )

    assert row["following_snapshot_complete"] == 1


# --------------------------------------------------
# 7. Live-only identity uniqueness
# --------------------------------------------------

def test_live_only_identity_included_once(
        unified_database,
):

    row = get_account(unified_database, "500")

    assert row["relationship_source"] == "LIVE_ONLY"
    assert row["has_export_record"] == 0

    assert row["identity_status"] == "MATCHED"

    assert row["export_is_follower"] is None
    assert row["export_is_following"] is None

    count = unified_database.execute(
        f"""
        SELECT COUNT(*)
        FROM {VIEW}
        WHERE user_id = '500'
        """
    ).fetchone()[0]

    assert count == 1


# --------------------------------------------------
# 8. Unresolved identity preservation
# --------------------------------------------------

def test_unresolved_identity_preserved(
        unified_database,
):

    row = unified_database.execute(
        f"""
        SELECT *
        FROM {VIEW}
        WHERE username = 'unresolved_follower'
        """
    ).fetchone()

    assert row is not None

    assert row["user_id"] is None
    assert row["identity_status"] == "UNMATCHED"

    assert row["is_follower"] == 1
    assert row["is_following"] is None

    assert row["in_latest_follower_snapshot"] == 0
    assert row["in_latest_following_snapshot"] == 0

    assert row["follower_membership_status"] == (
        "UNVERIFIED"
    )

    assert row["is_observed_mutual"] == 0


# --------------------------------------------------
# 9. Independent whitelist protections
# --------------------------------------------------

def test_independent_whitelist_protections(
        unified_database,
):

    with unified_database:

        unified_database.execute(
            """
            UPDATE followers
            SET is_whitelisted = 1
            WHERE user_id = '200'
            """
        )

    row = get_account(unified_database, "200")

    assert row["is_follower_whitelisted"] == 1
    assert row["is_following_whitelisted"] == 0

    with unified_database:

        unified_database.execute(
            """
            UPDATE followers
            SET is_whitelisted = 0
            WHERE user_id = '200'
            """
        )

        unified_database.execute(
            """
            UPDATE following
            SET is_whitelisted = 1
            WHERE user_id = '200'
            """
        )

    row = get_account(unified_database, "200")

    assert row["is_follower_whitelisted"] == 0
    assert row["is_following_whitelisted"] == 1


# --------------------------------------------------
# 10. Failed snapshots are ignored
# --------------------------------------------------

def test_failed_snapshot_ignored(
        unified_database,
):

    timestamp = "2026-01-02T00:00:00+00:00"

    with unified_database:

        unified_database.execute(
            """
            INSERT INTO following_snapshots (
                started_at,
                completed_at,
                expected_count,
                retrieved_count,
                status,
                is_complete,
                error_message
            )
            VALUES (?, ?, 3, 0, 'FAILED', 0, ?)
            """,
            (
                timestamp,
                timestamp,
                "Simulated extraction failure",
            ),
        )

    row = get_account(unified_database, "200")

    assert row["in_latest_following_snapshot"] == 1
    assert row["following_membership_status"] == "OBSERVED"
    assert row["is_observed_mutual"] == 1


# --------------------------------------------------
# 11. Audience cardinality and reconciliation
# --------------------------------------------------

def test_audience_cardinality(unified_database):

    metrics = unified_database.execute(
        f"""
        SELECT
            COUNT(*) AS total_records,

            COUNT(DISTINCT user_id)
                AS stable_identities,

            SUM(CASE
                WHEN user_id IS NULL
                THEN 1 ELSE 0
            END) AS unresolved_identities,

            SUM(in_latest_follower_snapshot)
                AS observed_followers,

            SUM(in_latest_following_snapshot)
                AS observed_following,

            SUM(is_observed_mutual)
                AS observed_mutual,

            SUM(is_follower)
                AS reconciled_followers,

            SUM(is_following)
                AS reconciled_following

        FROM {VIEW}
        """
    ).fetchone()

    assert metrics["total_records"] == 6
    assert metrics["stable_identities"] == 5
    assert metrics["unresolved_identities"] == 1

    assert metrics["observed_followers"] == 3
    assert metrics["observed_following"] == 2
    assert metrics["observed_mutual"] == 1

    assert metrics["reconciled_followers"] == 5
    assert metrics["reconciled_following"] == 2

    assert metrics["total_records"] == (
            metrics["stable_identities"]
            + metrics["unresolved_identities"]
    )

    duplicate_ids = unified_database.execute(
        f"""
        SELECT user_id
        FROM {VIEW}
        WHERE user_id IS NOT NULL
        GROUP BY user_id
        HAVING COUNT(*) > 1
        """
    ).fetchall()

    assert not duplicate_ids