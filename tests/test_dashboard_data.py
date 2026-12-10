import pytest
import pandas as pd

import src.database as database
import src.dashboard_data as dashboard_data

from src.curation import classify_audience


@pytest.fixture
def test_database(tmp_path, monkeypatch):
    """
    Initialize an isolated SQLite database using
    the application's actual schema.
    """

    db_path = tmp_path / "test_instagram.db"

    monkeypatch.setattr(
        database,
        "DB_PATH",
        db_path,
    )

    monkeypatch.setattr(
        dashboard_data,
        "DB_PATH",
        db_path,
    )

    database.initialize_database()

    return db_path

@pytest.fixture
def populated_database(test_database):

    timestamp = "2026-01-01T00:00:00+00:00"

    conn = database.get_connection()

    try:

        with conn:

            users = [
                ("100", "matched_follower"),
                ("200", "mutual_follower"),
                ("300", "historical_follower"),
                ("400", "live_only_follower"),
            ]

            conn.executemany("""
                INSERT INTO users (
                    user_id,
                    username,
                    first_seen_at,
                    last_seen_at
                )
                VALUES (?, ?, ?, ?)
            """, [
                (user_id, username, timestamp, timestamp)
                for user_id, username in users
            ])

            conn.executemany("""
                INSERT INTO followers (
                    user_id,
                    first_seen_at,
                    last_seen_at,
                    is_current
                )
                VALUES (?, ?, ?, 1)
            """, [
                (user_id, timestamp, timestamp)
                for user_id, username in users
            ])

            cursor = conn.execute("""
                INSERT INTO export_batches (
                    source,
                    source_checksum,
                    imported_at,
                    follower_count,
                    following_count,
                    status
                )
                VALUES (?, ?, ?, 4, 1, 'SUCCESS')
            """, (
                "test_export",
                "test_checksum",
                timestamp,
            ))

            batch_id = cursor.lastrowid

            relationships = [
                ("matched_follower", "follower"),
                ("mutual_follower", "follower"),
                ("mutual_follower", "following"),
                ("historical_follower", "follower"),
                ("unresolved_follower", "follower"),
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
                    timestamp,
                    f"https://www.instagram.com/{username}/",
                    "test_export.json",
                )
                for username, relationship_type
                in relationships
            ])

            mappings = [
                ("matched_follower", "100"),
                ("mutual_follower", "200"),
                ("historical_follower", "300"),
            ]

            conn.executemany("""
                INSERT INTO identity_mappings (
                    batch_id,
                    export_username,
                    user_id,
                    resolution_status,
                    resolution_method,
                    candidate_count,
                    resolved_at
                )
                VALUES (
                    ?, ?, ?, 'MATCHED',
                    'normalized_username', 1, ?
                )
            """, [
                (
                    batch_id,
                    username,
                    user_id,
                    timestamp,
                )
                for username, user_id in mappings
            ])

            conn.execute("""
                INSERT INTO identity_mappings (
                    batch_id,
                    export_username,
                    user_id,
                    resolution_status,
                    resolution_method,
                    candidate_count,
                    resolved_at
                )
                VALUES (
                    ?, 'unresolved_follower',
                    NULL, 'UNMATCHED',
                    'normalized_username', 0, ?
                )
            """, (batch_id, timestamp))

            cursor = conn.execute("""
                INSERT INTO follower_snapshots (
                    started_at,
                    completed_at,
                    expected_count,
                    retrieved_count,
                    status,
                    is_complete
                )
                VALUES (?, ?, 4, 3, 'PARTIAL', 0)
            """, (timestamp, timestamp))

            snapshot_id = cursor.lastrowid

            conn.executemany("""
                INSERT INTO follower_snapshot_members (
                    snapshot_id,
                    user_id,
                    observed_at
                )
                VALUES (?, ?, ?)
            """, [
                (snapshot_id, user_id, timestamp)
                for user_id in ["100", "200", "400"]
            ])

    finally:

        conn.close()

    return test_database

def test_load_audience_empty_database(test_database):

    df = dashboard_data.load_audience(90)

    assert isinstance(df, pd.DataFrame)

    assert df.empty

    assert "username" in df.columns

    assert "membership_status" in df.columns

def test_reconciled_audience_cardinality(
        populated_database,
):

    df = dashboard_data.load_audience(90)

    assert len(df) == 5

    assert df["is_follower"].sum() == 5

    assert df["username"].is_unique

    resolved = df[df["user_id"].notna()]

    assert resolved["user_id"].is_unique

def test_live_only_follower_is_included(
        populated_database,
):

    df = dashboard_data.load_audience(90)

    row = df.loc[
        df["user_id"] == "400"
        ].iloc[0]

    assert row["relationship_source"] == "LIVE_ONLY"

    assert row["membership_status"] == "OBSERVED"

    assert row["is_follower"] == 1

    assert row["in_latest_snapshot"] == 1

    assert pd.isna(row["is_following"])

    assert pd.isna(row["is_mutual"])

    assert pd.isna(row["follower_since"])

def test_historical_follower_is_retained(
        populated_database,
):

    df = dashboard_data.load_audience(90)

    row = df.loc[
        df["user_id"] == "300"
        ].iloc[0]

    assert row["relationship_source"] == "EXPORT_ONLY"

    assert row["membership_status"] == "UNVERIFIED"

    assert row["in_latest_snapshot"] == 0

def test_unresolved_identity_is_retained(
        populated_database,
):

    df = dashboard_data.load_audience(90)

    row = df.loc[
        df["username"] == "unresolved_follower"
        ].iloc[0]

    assert pd.isna(row["user_id"])

    assert row["identity_status"] == "UNMATCHED"

    assert row["membership_status"] == "UNVERIFIED"

    assert (
            row["engagement_evidence_status"]
            == "IDENTITY_UNRESOLVED"
    )

    assert pd.isna(row["total_engagements"])

def test_audience_metrics_reconcile(
        populated_database,
):

    df = dashboard_data.load_audience(90)

    metrics = dashboard_data.calculate_metrics(df)

    assert metrics["total_accounts"] == 5

    assert metrics["followers"] == 5

    assert metrics["following"] == 1

    assert metrics["mutual"] == 1

    assert metrics["observed_followers"] == 3

    assert metrics["unverified_followers"] == 2

    assert metrics["live_only_followers"] == 1

    assert metrics["unknown_following_status"] == 1

    assert metrics["followers"] == (
            metrics["observed_followers"]
            + metrics["unverified_followers"]
    )

def test_persistent_decisions_join_correctly(
        populated_database,
):

    from src.whitelist import add_to_whitelist

    from src.review import save_review_decision

    add_to_whitelist("100")

    save_review_decision(
        user_id="100",
        decision="KEEP",
        notes="Integration test",
    )

    df = dashboard_data.load_audience(90)

    row = df.loc[
        df["user_id"] == "100"
        ].iloc[0]

    assert row["is_whitelisted"] == 1

    assert row["review_decision"] == "KEEP"

    assert row["review_notes"] == "Integration test"

    classified = classify_audience(df)

    protected = classified.loc[
        classified["user_id"] == "100"
        ].iloc[0]

    assert protected["curation_status"] == "PROTECTED"

def test_reconciled_classification_safety(
        populated_database,
):

    df = dashboard_data.load_audience(90)

    classified = classify_audience(df)

    statuses = classified.set_index(
        "username"
    )["curation_status"].to_dict()

    assert statuses["matched_follower"] == (
        "REVIEW_CANDIDATE"
    )

    assert statuses["mutual_follower"] == (
        "PROTECTED"
    )

    assert statuses["historical_follower"] == (
        "UNKNOWN"
    )

    assert statuses["live_only_follower"] == (
        "UNKNOWN"
    )

    assert statuses["unresolved_follower"] == (
        "UNKNOWN"
    )

def test_latest_snapshot_empty_database(test_database):

    snapshot = dashboard_data.load_latest_snapshot()

    assert snapshot is None


def test_latest_snapshot_metadata(populated_database):

    snapshot = dashboard_data.load_latest_snapshot()

    assert snapshot is not None

    assert snapshot["expected_count"] == 4

    assert snapshot["retrieved_count"] == 3

    assert snapshot["status"] == "PARTIAL"

    assert snapshot["is_complete"] == 0

    assert snapshot["coverage_pct"] == 75.0


def test_relationship_distribution_reconciles(
        populated_database,
):

    df = dashboard_data.load_audience(90)

    counts = df["relationship_status"].value_counts()

    assert counts.get("MUTUAL", 0) == 1

    assert counts.get("FOLLOWER_ONLY", 0) == 3

    assert counts.get("FOLLOWING_ONLY", 0) == 0

    assert counts.get(
        "FOLLOWER_RELATIONSHIP_UNKNOWN", 0
    ) == 1

    assert counts.sum() == len(df)
