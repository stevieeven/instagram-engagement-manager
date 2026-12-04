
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
            "follower_snapshot_members"
        ]

        print("\n--- TABLE COUNTS ---")

        for table in tables:
            count = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            print(f"{table:<25} {count:>8}")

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

        print("\n--- DATABASE INTEGRITY ---")

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        print(f"Integrity check: {integrity}")

        violations = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print(
            f"Foreign key violations: "
            f"{len(violations)}"
        )

        print("\n--- DUPLICATE FOLLOWERS ---")

        duplicates = conn.execute("""
            SELECT user_id, COUNT(*)
            FROM followers
            GROUP BY user_id
            HAVING COUNT(*) > 1
        """).fetchall()

        print(f"Duplicate records: {len(duplicates)}")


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

        for row in snapshots:
            print(dict(row))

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

    finally:
        conn.close()


if __name__ == "__main__":
    main()
