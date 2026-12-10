
from src.database import get_connection


def main():

    conn = get_connection()

    try:

        print("\n=== DATABASE INSPECTION ===")

        tables = [
            "users",
            "followers",
            "media",
            "engagement_events",
            "ingestion_runs",
            "follower_snapshots",
            "follower_snapshot_members",
            "export_batches",
            "export_relationships",
            "identity_mappings",
            "following",
            "following_snapshots",
            "following_snapshot_members"
        ]

        print("\n--- TABLE COUNTS ---")

        for table in tables:

            count = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            print(f"{table:<30} {count:>8}")

        # ----------------------------------------
        # INGESTION HISTORY
        # ----------------------------------------

        print("\n--- INGESTION HISTORY ---")

        runs = conn.execute("""
            SELECT
                run_id,
                source,
                status,
                records_retrieved,
                started_at,
                completed_at
            FROM ingestion_runs
            ORDER BY run_id DESC
            LIMIT 10
        """).fetchall()

        for run in runs:
            print(dict(run))

        # ----------------------------------------
        # DATABASE INTEGRITY
        # ----------------------------------------

        print("\n--- DATABASE INTEGRITY ---")

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        integrity_results = [
            row[0] for row in integrity
        ]

        print(
            f"Integrity check: "
            f"{'; '.join(integrity_results)}"
        )

        violations = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print(
            f"Foreign key violations: "
            f"{len(violations)}"
        )

        # ----------------------------------------
        # DUPLICATE FOLLOWERS
        # ----------------------------------------

        print("\n--- DUPLICATE FOLLOWERS ---")

        duplicates = conn.execute("""
            SELECT user_id, COUNT(*)
            FROM followers
            GROUP BY user_id
            HAVING COUNT(*) > 1
        """).fetchall()

        print(f"Duplicate records: {len(duplicates)}")

        # ----------------------------------------
        # FOLLOWER SNAPSHOT HISTORY
        # ----------------------------------------

        print("\n--- FOLLOWER SNAPSHOT HISTORY ---")

        snapshots = conn.execute("""
            SELECT
                snapshot_id,
                expected_count,
                retrieved_count,
                status,
                is_complete,
                ROUND(
                    100.0 * retrieved_count /
                    NULLIF(expected_count, 0),
                    2
                ) AS coverage_pct
            FROM follower_snapshots
            ORDER BY snapshot_id DESC
            LIMIT 10
        """).fetchall()

        if not snapshots:
            print("No follower snapshots found.")

        for row in snapshots:
            print(dict(row))

        # ----------------------------------------
        # SNAPSHOT RECONCILIATION
        # ----------------------------------------

        print("\n--- SNAPSHOT RECONCILIATION ---")

        reconciliation = conn.execute("""
            SELECT
                s.snapshot_id,
                s.retrieved_count,
                COUNT(sm.user_id) AS persisted_members,
                CASE
                    WHEN s.retrieved_count =
                         COUNT(sm.user_id)
                    THEN 'PASS'
                    ELSE 'FAIL'
                END AS validation
            FROM follower_snapshots s
            LEFT JOIN follower_snapshot_members sm
                ON s.snapshot_id = sm.snapshot_id
            GROUP BY
                s.snapshot_id,
                s.retrieved_count
            ORDER BY s.snapshot_id DESC
        """).fetchall()

        for row in reconciliation:
            print(dict(row))

        # ----------------------------------------
        # EXPORT BATCH HISTORY
        # ----------------------------------------

        print("\n--- EXPORT BATCH HISTORY ---")

        batches = conn.execute("""
            SELECT
                batch_id,
                source,
                imported_at,
                exported_at,
                follower_count,
                following_count,
                status
            FROM export_batches
            ORDER BY batch_id DESC
            LIMIT 10
        """).fetchall()

        if not batches:
            print("No export batches found.")

        for batch in batches:
            print(dict(batch))

        # ----------------------------------------
        # EXPORT RELATIONSHIP COUNTS
        # ----------------------------------------

        print("\n--- EXPORT RELATIONSHIP COUNTS ---")

        relationships = conn.execute("""
            SELECT
                batch_id,
                relationship_type,
                COUNT(*) AS record_count
            FROM export_relationships
            GROUP BY
                batch_id,
                relationship_type
            ORDER BY
                batch_id DESC,
                relationship_type
        """).fetchall()

        if not relationships:
            print("No export relationships found.")

        for relationship in relationships:
            print(dict(relationship))

        # ----------------------------------------
        # EXPORT RECONCILIATION
        # ----------------------------------------

        print("\n--- EXPORT RECONCILIATION ---")

        export_reconciliation = conn.execute("""
            WITH persisted AS (

                SELECT
                    batch_id,

                    SUM(
                        CASE
                            WHEN relationship_type = 'follower'
                            THEN 1 ELSE 0
                        END
                    ) AS persisted_followers,

                    SUM(
                        CASE
                            WHEN relationship_type = 'following'
                            THEN 1 ELSE 0
                        END
                    ) AS persisted_following

                FROM export_relationships

                GROUP BY batch_id

            )

            SELECT
                b.batch_id,

                b.follower_count AS expected_followers,

                COALESCE(
                    p.persisted_followers, 0
                ) AS persisted_followers,

                b.following_count AS expected_following,

                COALESCE(
                    p.persisted_following, 0
                ) AS persisted_following,

                CASE
                    WHEN b.follower_count =
                         COALESCE(p.persisted_followers, 0)

                    AND b.following_count =
                        COALESCE(p.persisted_following, 0)

                    THEN 'PASS'
                    ELSE 'FAIL'
                END AS validation

            FROM export_batches b

            LEFT JOIN persisted p
                ON b.batch_id = p.batch_id

            ORDER BY b.batch_id DESC
        """).fetchall()

        if not export_reconciliation:
            print("No export batches to reconcile.")

        for row in export_reconciliation:
            print(dict(row))

        # ----------------------------------------
        # IDENTITY RESOLUTION SUMMARY
        # ----------------------------------------

        print("\n--- IDENTITY RESOLUTION SUMMARY ---")

        mappings = conn.execute("""
            WITH batch_totals AS (

                SELECT
                    batch_id,
                    COUNT(DISTINCT export_username)
                        AS total_identities

                FROM identity_mappings

                GROUP BY batch_id

            )

            SELECT
                m.batch_id,
                m.resolution_status,

                COUNT(*) AS identity_count,

                ROUND(
                    100.0 * COUNT(*) /
                    NULLIF(t.total_identities, 0),
                    2
                ) AS percentage

            FROM identity_mappings m

            JOIN batch_totals t
                ON m.batch_id = t.batch_id

            GROUP BY
                m.batch_id,
                m.resolution_status,
                t.total_identities

            ORDER BY
                m.batch_id DESC,
                m.resolution_status
        """).fetchall()

        if not mappings:
            print("No identity mappings found.")

        for mapping in mappings:
            print(dict(mapping))

    finally:

        conn.close()


if __name__ == "__main__":
    main()
