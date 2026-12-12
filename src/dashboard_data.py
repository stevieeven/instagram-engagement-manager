import sqlite3

import pandas as pd

from src.database import DB_PATH

from datetime import datetime, timedelta, timezone

from src.action_reconciliation import reconcile_with_action_history


def load_audience(
        lookback_days: int | None = 90
) -> pd.DataFrame:

    cutoff = None

    if lookback_days is not None:
        cutoff = (
                datetime.now(timezone.utc)
                - timedelta(days=lookback_days)
        ).isoformat()

    query = """
        WITH latest_snapshot AS (

            SELECT MAX(snapshot_id) AS snapshot_id
            FROM follower_snapshots
            WHERE status IN ('SUCCESS', 'PARTIAL')
        
        ),

        recent_engagement AS (

            SELECT
                e.user_id,

                COUNT(*) AS total_engagements,

                SUM(CASE
                    WHEN e.engagement_type = 'post_like'
                    THEN 1 ELSE 0
                END) AS post_likes,

                SUM(CASE
                    WHEN e.engagement_type = 'post_comment'
                    THEN 1 ELSE 0
                END) AS post_comments,

                SUM(CASE
                    WHEN e.engagement_type = 'story_like'
                    THEN 1 ELSE 0
                END) AS story_likes,

                SUM(CASE
                    WHEN e.engagement_type = 'story_reply'
                    THEN 1 ELSE 0
                END) AS story_replies,

                MAX(e.last_observed_at)
                    AS last_observed_engagement,

                MAX(e.engaged_at)
                    AS last_known_engagement_at

            FROM engagement_events e

            JOIN media m
                ON e.media_id = m.media_id

            WHERE (
                :cutoff IS NULL
                OR julianday(
                    COALESCE(e.engaged_at, m.published_at)
                ) >= julianday(:cutoff)
            )

            GROUP BY e.user_id
        )

        SELECT
            r.username,
            r.user_id,
            r.is_follower,
            r.is_following,
            r.is_mutual,
            r.relationship_status,
            r.follower_since,
            r.following_since,
            r.identity_status,
            r.relationship_source,
            r.membership_status,
            r.first_seen_at,
            r.observed_at,
            
            COALESCE(rd.decision, 'PENDING') AS review_decision,

            COALESCE(rd.notes, '') AS review_notes,
            
            rd.created_at AS review_created_at,
            
            rd.updated_at AS review_updated_at,
            
            COALESCE(f.is_whitelisted, 0) AS is_whitelisted,
        
            CASE
                WHEN sm.user_id IS NOT NULL THEN 1
                ELSE 0
            END AS in_latest_snapshot,

            CASE WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.total_engagements, 0)
            END AS total_engagements,

            CASE WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.post_likes, 0)
            END AS post_likes,

            CASE WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.post_comments, 0)
            END AS post_comments,

            CASE WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.story_likes, 0)
            END AS story_likes,

            CASE WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.story_replies, 0)
            END AS story_replies,

            e.last_observed_engagement,
            e.last_known_engagement_at,

            CASE
                WHEN r.identity_status <> 'MATCHED'
                    THEN 'IDENTITY_UNRESOLVED'

                WHEN COALESCE(e.total_engagements, 0) > 0
                    THEN 'ENGAGEMENT_OBSERVED'

                ELSE 'NO_ENGAGEMENT_OBSERVED'

            END AS engagement_evidence_status

        FROM v_reconciled_audience r
        
        LEFT JOIN review_decisions rd
        ON r.user_id = rd.user_id
        AND r.identity_status = 'MATCHED'
        AND r.is_follower = 1
        
        LEFT JOIN followers f
        ON r.user_id = f.user_id
        AND r.identity_status = 'MATCHED'
    
        LEFT JOIN follower_snapshot_members sm
        ON r.user_id = sm.user_id
        AND r.identity_status = 'MATCHED'
        AND sm.snapshot_id = (
            SELECT snapshot_id
            FROM latest_snapshot
        )

        LEFT JOIN recent_engagement e
            ON r.user_id = e.user_id
            AND r.identity_status = 'MATCHED'

        WHERE r.batch_id = (
            SELECT MAX(batch_id)
            FROM export_batches
            WHERE status = 'SUCCESS'
        )

        ORDER BY r.username
    """

    conn = sqlite3.connect(
        DB_PATH.resolve().as_uri() + "?mode=ro",
        uri=True
    )

    try:
        return pd.read_sql_query(
            query,
            conn,
            params={"cutoff": cutoff}
        )

    finally:
        conn.close()

def calculate_metrics(df: pd.DataFrame) -> dict:
    """
    Calculate high-level audience metrics.
    """

    followers = df[df["is_follower"] == 1]

    return {
        "total_accounts": len(df),

        "followers": int(
            df["is_follower"].sum()
        ),

        "following": int(
            df["is_following"].sum()
        ),

        "mutual": int(
            df["is_mutual"].sum()
        ),

        "engaged_followers": int(
            (
                    followers["engagement_evidence_status"]
                    == "ENGAGEMENT_OBSERVED"
            ).sum()
        ),

        "no_engagement_observed": int(
            (
                    followers["engagement_evidence_status"]
                    == "NO_ENGAGEMENT_OBSERVED"
            ).sum()
        ),

        "unresolved_followers": int(
            (
                    followers["engagement_evidence_status"]
                    == "IDENTITY_UNRESOLVED"
            ).sum()
        ),
        "observed_followers": int(
            (
                    (df["is_follower"] == 1)
                    & (df["in_latest_snapshot"] == 1)
            ).sum()
        ),

        "unverified_followers": int(
            (
                    (df["is_follower"] == 1)
                    & (df["in_latest_snapshot"] == 0)
            ).sum()
        ),

        "live_only_followers": int(
            (
                    (df["is_follower"] == 1)
                    & (df["relationship_source"] == "LIVE_ONLY")
            ).sum()
        ),

        "unknown_following_status": int(
            df["is_following"].isna().sum()
        )
    }

def load_latest_snapshot(
        relationship: str = "followers",
) -> dict | None:
    """
    Retrieve metadata for the latest usable
    follower or following snapshot.
    """

    snapshot_tables = {
        "followers": "follower_snapshots",
        "following": "following_snapshots",
    }

    if relationship not in snapshot_tables:

        raise ValueError(
            f"Unsupported relationship: {relationship}"
        )

    table = snapshot_tables[relationship]

    query = f"""
        SELECT
            snapshot_id,
            started_at,
            completed_at,
            expected_count,
            retrieved_count,
            status,
            is_complete

        FROM {table}

        WHERE status IN ('SUCCESS', 'PARTIAL')

        ORDER BY snapshot_id DESC

        LIMIT 1
    """

    conn = sqlite3.connect(
        DB_PATH.resolve().as_uri() + "?mode=ro",
        uri=True,
        )

    conn.row_factory = sqlite3.Row

    try:

        row = conn.execute(query).fetchone()

        if row is None:
            return None

        snapshot = dict(row)

        expected = snapshot["expected_count"]
        retrieved = snapshot["retrieved_count"]

        snapshot["coverage_pct"] = (
            round(retrieved / expected * 100, 2)
            if expected is not None and expected > 0
            else None
        )

        return snapshot

    finally:

        conn.close()

def load_unified_audience() -> pd.DataFrame:
    """
    Retrieve the reconciled bidirectional relationship
    population from historical and live data sources.

    Preserve nullable relationship flags to distinguish
    unknown membership from confirmed absence.
    """

    query = """
        SELECT r.*,
            COALESCE(fr.decision, 'PENDING') AS following_review_decision,
            COALESCE(fr.notes, '') AS following_review_notes,
            fr.created_at AS following_review_created_at,
            fr.updated_at AS following_review_updated_at
        FROM v_unified_live_relationships r
        LEFT JOIN following_review_decisions fr
            ON r.user_id = fr.user_id
            AND r.identity_status = 'MATCHED'
        ORDER BY r.username COLLATE NOCASE
    """

    conn = sqlite3.connect(
        DB_PATH.resolve().as_uri() + "?mode=ro",
        uri=True,
        )

    try:

        audience = pd.read_sql_query(query, conn)

    finally:

        conn.close()

    return apply_action_reconciliation(audience)

def calculate_unified_metrics(
        df: pd.DataFrame,
) -> dict:
    """
    Calculate audience metrics while distinguishing
    live observations from historical reconciliation.
    """

    observed_followers = (
            df["in_latest_follower_snapshot"] == 1
    )

    observed_following = (
            df["in_latest_following_snapshot"] == 1
    )

    observed_mutual = (
            observed_followers & observed_following
    )

    observed_accounts = (
            observed_followers | observed_following
    )

    return {

        "total_accounts": len(df),

        "stable_identities": int(
            df["user_id"].nunique()
        ),

        "unresolved_identities": int(
            (df["identity_status"] != "MATCHED").sum()
        ),

        "observed_followers": int(
            observed_followers.sum()
        ),

        "observed_following": int(
            observed_following.sum()
        ),

        "observed_mutual": int(
            observed_mutual.sum()
        ),

        "unique_live_accounts": int(
            observed_accounts.sum()
        ),

        "observed_follower_only": int(
            (
                    observed_followers
                    & ~observed_following
            ).sum()
        ),

        "observed_following_only": int(
            (
                    observed_following
                    & ~observed_followers
            ).sum()
        ),

        "not_observed": int(
            (~observed_accounts).sum()
        ),

        "reconciled_followers": int(
            (df["is_follower"] == 1).sum()
        ),

        "reconciled_following": int(
            (df["is_following"] == 1).sum()
        ),

        "reconciled_mutual": int(
            (df["is_mutual"] == 1).sum()
        ),

        "unverified_followers": int(
            (
                    df["follower_membership_status"]
                    == "UNVERIFIED"
            ).sum()
        ),

        "unverified_following": int(
            (
                    df["following_membership_status"]
                    == "UNVERIFIED"
            ).sum()
        ),

        "unknown_follower_status": int(
            (
                    df["follower_membership_status"]
                    == "UNKNOWN"
            ).sum()
        ),

        "unknown_following_status": int(
            (
                    df["following_membership_status"]
                    == "UNKNOWN"
            ).sum()
        ),

        "export_and_live": int(
            (
                    df["relationship_source"]
                    == "EXPORT_AND_LIVE"
            ).sum()
        ),

        "export_only": int(
            (
                    df["relationship_source"]
                    == "EXPORT_ONLY"
            ).sum()
        ),

        "live_only": int(
            (
                    df["relationship_source"]
                    == "LIVE_ONLY"
            ).sum()
        ),
    }

def load_trimming_audience(
        lookback_days: int = 90,
        reference_time: datetime | None = None,
) -> pd.DataFrame:
    """
    Retrieve unified relationship evidence and
    engagement counts for audience trimming.

    This operation is read-only.
    """

    if (
            isinstance(lookback_days, bool)
            or not isinstance(lookback_days, int)
            or lookback_days <= 0
    ):
        raise ValueError(
            "lookback_days must be a positive integer"
        )

    if reference_time is None:
        reference_time = datetime.now(timezone.utc)

    if reference_time.utcoffset() is None:
        raise ValueError(
            "reference_time must be timezone-aware"
        )

    reference_time = reference_time.astimezone(
        timezone.utc
    )

    cutoff = reference_time - timedelta(
        days=lookback_days
    )

    query = """
        WITH recent_engagement AS (

            SELECT
                e.user_id,

                SUM(CASE
                    WHEN e.engagement_type = 'post_like'
                    THEN 1 ELSE 0
                END) AS post_likes,

                SUM(CASE
                    WHEN e.engagement_type = 'post_comment'
                    THEN 1 ELSE 0
                END) AS post_comments,

                SUM(CASE
                    WHEN e.engagement_type = 'story_like'
                    THEN 1 ELSE 0
                END) AS story_likes

            FROM engagement_events e

            JOIN media m
                ON e.media_id = m.media_id

            WHERE julianday(
                COALESCE(
                    e.engaged_at,
                    m.published_at
                )
            ) BETWEEN julianday(:cutoff)
                AND julianday(:reference_time)

            GROUP BY e.user_id
        )

        SELECT
            r.*,

            CASE WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.post_likes, 0)
            END AS post_likes,

            CASE WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.post_comments, 0)
            END AS post_comments,

            CASE WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.story_likes, 0)
            END AS story_likes

        FROM v_unified_live_relationships r

        LEFT JOIN recent_engagement e
            ON r.user_id = e.user_id
            AND r.identity_status = 'MATCHED'

        ORDER BY r.username COLLATE NOCASE
    """

    conn = sqlite3.connect(
        DB_PATH.resolve().as_uri() + "?mode=ro",
        uri=True,
        )

    try:

        audience = pd.read_sql_query(
            query,
            conn,
            params={
                "cutoff": cutoff.isoformat(),
                "reference_time": (
                    reference_time.isoformat()
                ),
            },
        )

    finally:

        conn.close()

    return apply_action_reconciliation(audience)

def apply_action_reconciliation(
        audience: pd.DataFrame,
) -> pd.DataFrame:

    """Enrich audience data with current membership evidence."""

    audience = audience.copy()

    follower_snapshot = load_latest_snapshot("followers")
    following_snapshot = load_latest_snapshot("following")

    audience["follower_snapshot_completed_at"] = (
        follower_snapshot["completed_at"]
        if follower_snapshot
        else None
    )

    audience["following_snapshot_completed_at"] = (
        following_snapshot["completed_at"]
        if following_snapshot
        else None
    )

    return reconcile_with_action_history(audience)
