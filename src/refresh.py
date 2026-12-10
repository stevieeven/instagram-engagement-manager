from collections.abc import Callable
from time import perf_counter

from src.database import get_connection
from src.instagram_client import authenticate
from src.ingestion import (
    ingest_follower_snapshot,
    ingest_following_snapshot,
    ingest_media,
    ingest_post_engagement,
    ingest_story_engagement,
)
from src.identity_resolution import resolve_identities


def validate_database() -> None:
    """Validate database integrity and both snapshot directions."""
    conn = get_connection()
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchall()
        if [row[0] for row in integrity] != ["ok"]:
            raise RuntimeError("Database integrity check failed.")
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Foreign key violations detected.")

        for direction in ("follower", "following"):
            mismatches = conn.execute(f"""
                SELECT s.snapshot_id
                FROM {direction}_snapshots s
                LEFT JOIN {direction}_snapshot_members m
                    ON s.snapshot_id = m.snapshot_id
                WHERE s.status IN ('SUCCESS', 'PARTIAL')
                GROUP BY s.snapshot_id, s.retrieved_count
                HAVING COUNT(m.user_id) != s.retrieved_count
            """).fetchall()
            if mismatches:
                raise RuntimeError(
                    f"{direction.capitalize()} snapshot reconciliation failed."
                )

        print("Database integrity: PASS")
        print("Foreign key validation: PASS")
        print("Follower snapshot reconciliation: PASS")
        print("Following snapshot reconciliation: PASS")
    finally:
        conn.close()


def validate_refresh_prerequisites() -> None:
    """Require a successful export before remote API calls."""
    conn = get_connection()
    try:
        batch = conn.execute("""
            SELECT batch_id FROM export_batches
            WHERE status = 'SUCCESS'
            ORDER BY batch_id DESC LIMIT 1
        """).fetchone()
        if batch is None:
            raise RuntimeError(
                "No successful export batch found. "
                "Import an Instagram export before refreshing."
            )
    finally:
        conn.close()


def run_stage(name, operation, progress_callback=None):
    """Execute a pipeline stage and report its status."""
    def notify(status, elapsed=0.0):
        if progress_callback is not None:
            progress_callback(name, status, elapsed)

    print(f"\n--- {name.upper()} ---")
    started = perf_counter()
    notify("RUNNING")
    try:
        result = operation()
    except Exception:
        elapsed = perf_counter() - started
        print(f"{name}: FAILED ({elapsed:.2f}s)")
        notify("FAILED", elapsed)
        raise
    elapsed = perf_counter() - started
    print(f"{name}: SUCCESS ({elapsed:.2f}s)")
    notify("SUCCESS", elapsed)
    return result


def refresh_audience(
        followers: int = 800,
        posts: int = 5,
        engagement_posts: int = 3,
        progress_callback: Callable | None = None,
        authentication_provider: Callable | None = None,
        *,
        following: int = 1000,
) -> dict:
    """Refresh both relationship directions and engagement.

    Previously committed stages remain persisted on subsequent failure.
    """
    def execute_stage(name, operation):
        return run_stage(name, operation, progress_callback=progress_callback)

    parameters = {
        "followers": followers,
        "following": following,
        "posts": posts,
        "engagement_posts": engagement_posts,
    }
    for name, value in parameters.items():
        if type(value) is not int or value <= 0:
            raise ValueError(f"{name} must be a positive integer.")

    started = perf_counter()
    results = {}
    print("\n=== AUDIENCE REFRESH PIPELINE ===")
    execute_stage("Prerequisite validation", validate_refresh_prerequisites)
    client = execute_stage(
        "Authentication",
        authentication_provider if authentication_provider is not None else authenticate,
    )
    print(f"Authenticated user ID: {client.user_id}")
    results["followers_retrieved"] = execute_stage(
        "Follower snapshot", lambda: ingest_follower_snapshot(client, amount=followers)
    )
    results["following_retrieved"] = execute_stage(
        "Following snapshot", lambda: ingest_following_snapshot(client, amount=following)
    )
    results["posts_retrieved"] = execute_stage(
        "Media ingestion", lambda: ingest_media(client, source="posts", amount=posts)
    )
    results["post_engagements_retrieved"] = execute_stage(
        "Post engagement", lambda: ingest_post_engagement(client, amount=engagement_posts)
    )
    results["story_engagements_retrieved"] = execute_stage(
        "Story engagement", lambda: ingest_story_engagement(client)
    )
    results["identity_mappings"] = execute_stage("Identity resolution", resolve_identities)
    execute_stage("Database validation", validate_database)
    results["duration_seconds"] = round(perf_counter() - started, 2)
    print("\n=== REFRESH SUMMARY ===")
    for name, value in results.items():
        print(f"{name:<35} {value:>10}")
    print("\nAudience refresh completed successfully.")
    return results
