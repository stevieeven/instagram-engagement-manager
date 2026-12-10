from src.database import get_connection


def main():

    conn = get_connection()

    try:

        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")

        print(
            "\n=== UNIFIED LIVE RELATIONSHIPS ==="
        )

        metrics = conn.execute(
            """
            SELECT

                COUNT(*) AS total_records,

                COUNT(DISTINCT user_id)
                    AS stable_identities,

                SUM(CASE
                    WHEN identity_status <> 'MATCHED'
                    THEN 1 ELSE 0
                END) AS unresolved_identities,

                COALESCE(
                    SUM(in_latest_follower_snapshot),
                    0
                ) AS observed_followers,

                COALESCE(
                    SUM(in_latest_following_snapshot),
                    0
                ) AS observed_following,

                COALESCE(
                    SUM(is_observed_mutual),
                    0
                ) AS observed_mutual,

                COALESCE(
                    SUM(is_follower),
                    0
                ) AS reconciled_followers,

                COALESCE(
                    SUM(is_following),
                    0
                ) AS reconciled_following,

                COALESCE(
                    SUM(is_mutual),
                    0
                ) AS reconciled_mutual

            FROM v_unified_live_relationships
            """
        ).fetchone()

        print("\n--- AUDIENCE METRICS ---")

        for key in metrics.keys():

            print(f"{key:<32} {metrics[key]}")

        distributions = {

            "LIVE RELATIONSHIP STATUS":
                "live_relationship_status",

            "RELATIONSHIP SOURCE":
                "relationship_source",

            "FOLLOWER MEMBERSHIP":
                "follower_membership_status",

            "FOLLOWING MEMBERSHIP":
                "following_membership_status",

        }

        for label, column in distributions.items():

            print(f"\n--- {label} ---")

            rows = conn.execute(
                f"""
                SELECT
                    {column} AS category,
                    COUNT(*) AS record_count

                FROM v_unified_live_relationships

                GROUP BY {column}

                ORDER BY record_count DESC
                """
            ).fetchall()

            for row in rows:

                print(
                    f"{row['category']:<32} "
                    f"{row['record_count']}"
                )

        duplicate_ids = conn.execute(
            """
            SELECT COUNT(*)
            FROM (

                SELECT user_id

                FROM v_unified_live_relationships

                WHERE user_id IS NOT NULL

                GROUP BY user_id

                HAVING COUNT(*) > 1

            )
            """
        ).fetchone()[0]

        invalid_mutuals = conn.execute(
            """
            SELECT COUNT(*)

            FROM v_unified_live_relationships

            WHERE is_observed_mutual = 1

            AND (
                in_latest_follower_snapshot <> 1
                OR in_latest_following_snapshot <> 1
            )
            """
        ).fetchone()[0]

        invalid_membership = conn.execute(
            """
            SELECT COUNT(*)

            FROM v_unified_live_relationships

            WHERE (

                in_latest_follower_snapshot = 1

                AND (
                    is_follower IS NOT 1
                    OR follower_membership_status
                        <> 'OBSERVED'
                )

            )

            OR (

                in_latest_following_snapshot = 1

                AND (
                    is_following IS NOT 1
                    OR following_membership_status
                        <> 'OBSERVED'
                )

            )
            """
        ).fetchone()[0]

        print("\n--- VALIDATION ---")

        assert duplicate_ids == 0

        print("Stable identity uniqueness: PASS")

        assert invalid_mutuals == 0

        print("Observed mutual consistency: PASS")

        assert invalid_membership == 0

        print("Observed membership consistency: PASS")

        assert metrics["total_records"] == (

                metrics["stable_identities"]
                + metrics["unresolved_identities"]

        )

        print("Audience cardinality: PASS")

        expected_snapshots = (

            (
                "follower_snapshots",
                "observed_followers",
            ),

            (
                "following_snapshots",
                "observed_following",
            ),

        )

        for table, metric in expected_snapshots:

            row = conn.execute(
                f"""
                SELECT retrieved_count

                FROM {table}

                WHERE status IN ('SUCCESS', 'PARTIAL')

                ORDER BY snapshot_id DESC

                LIMIT 1
                """
            ).fetchone()

            expected = row[0] if row else 0

            assert metrics[metric] == expected

            print(f"{metric}: PASS")

        print(
            "\nUnified live relationship "
            "reconciliation: PASS"
        )

    finally:

        conn.close()


if __name__ == "__main__":

    main()