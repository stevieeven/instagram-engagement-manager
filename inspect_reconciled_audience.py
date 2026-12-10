from src.database import get_connection


def inspect_reconciled_audience():

    conn = get_connection()

    try:

        conn.execute("PRAGMA query_only = ON")

        print("\n=== RECONCILED AUDIENCE ===")

        summary = conn.execute("""
            SELECT
                COUNT(*) AS total_accounts,

                SUM(is_follower) AS followers,

                SUM(is_following) AS known_following,

                SUM(is_mutual) AS known_mutual,

                SUM(in_latest_snapshot)
                    AS observed_followers,

                SUM(
                    CASE
                        WHEN is_following IS NULL THEN 1
                        ELSE 0
                    END
                ) AS unknown_following_status

            FROM v_reconciled_audience
        """).fetchone()

        for key in summary.keys():

            print(f"{key:<30} {summary[key]}")

        print("\n=== RELATIONSHIP SOURCES ===")

        rows = conn.execute("""
            SELECT
                relationship_source,
                COUNT(*) AS accounts

            FROM v_reconciled_audience

            GROUP BY relationship_source

            ORDER BY relationship_source
        """).fetchall()

        for row in rows:

            print(dict(row))

        print("\n=== FOLLOWER MEMBERSHIP ===")

        rows = conn.execute("""
            SELECT
                membership_status,
                COUNT(*) AS accounts

            FROM v_reconciled_audience

            WHERE is_follower = 1

            GROUP BY membership_status
        """).fetchall()

        for row in rows:

            print(dict(row))

        print("\n=== LIVE-ONLY FOLLOWERS ===")

        rows = conn.execute("""
            SELECT
                username,
                user_id,
                relationship_status,
                membership_status,
                first_seen_at

            FROM v_reconciled_audience

            WHERE relationship_source = 'LIVE_ONLY'

            ORDER BY username
        """).fetchall()

        for row in rows:

            print(dict(row))

        print("\n=== VALIDATION ===")

        duplicate_ids = conn.execute("""
            SELECT
                user_id,
                COUNT(*) AS occurrences

            FROM v_reconciled_audience

            WHERE user_id IS NOT NULL

            GROUP BY user_id

            HAVING COUNT(*) > 1
        """).fetchall()

        duplicate_usernames = conn.execute("""
            SELECT
                LOWER(TRIM(username)) AS username,
                COUNT(*) AS occurrences

            FROM v_reconciled_audience

            GROUP BY LOWER(TRIM(username))

            HAVING COUNT(*) > 1
        """).fetchall()

        snapshot = conn.execute("""
            SELECT retrieved_count

            FROM follower_snapshots

            WHERE status IN ('SUCCESS', 'PARTIAL')

            ORDER BY snapshot_id DESC

            LIMIT 1
        """).fetchone()

        assert snapshot is not None

        assert not duplicate_ids, [
            dict(row) for row in duplicate_ids
        ]

        assert not duplicate_usernames, [
            dict(row) for row in duplicate_usernames
        ]

        assert (
                summary["observed_followers"]
                == snapshot["retrieved_count"]
        )

        print("Stable identity uniqueness: PASS")
        print("Username uniqueness: PASS")
        print("Live membership reconciliation: PASS")

        print("\nReconciliation completed successfully.")

    finally:

        conn.close()


if __name__ == "__main__":

    inspect_reconciled_audience()