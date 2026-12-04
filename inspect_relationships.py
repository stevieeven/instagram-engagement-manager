
from src.database import get_connection


def main():

    conn = get_connection()

    try:

        print("\n=== UNIFIED RELATIONSHIP ANALYTICS ===")

        batch = conn.execute("""
            SELECT batch_id
            FROM export_batches
            WHERE status = 'SUCCESS'
            ORDER BY batch_id DESC
            LIMIT 1
        """).fetchone()

        if not batch:

            print("No successful export batches found.")
            return

        batch_id = batch["batch_id"]

        print(f"\nExport batch: {batch_id}")

        print("\n--- RELATIONSHIP SUMMARY ---")

        summary = conn.execute("""
            SELECT
                COUNT(*) AS total_identities,

                COALESCE(SUM(is_follower), 0)
                    AS followers,

                COALESCE(SUM(is_following), 0)
                    AS following,

                COALESCE(SUM(is_mutual), 0)
                    AS mutual

            FROM v_unified_relationships

            WHERE batch_id = ?
        """, (batch_id,)).fetchone()

        for key in summary.keys():
            print(f"{key:<25} {summary[key]:>8}")

        print("\n--- RELATIONSHIP DISTRIBUTION ---")

        distribution = conn.execute("""
            SELECT
                relationship_status,
                COUNT(*) AS identity_count
            FROM v_unified_relationships
            WHERE batch_id = ?
            GROUP BY relationship_status
            ORDER BY relationship_status
        """, (batch_id,)).fetchall()

        for row in distribution:
            print(dict(row))

        print("\n--- IDENTITY COVERAGE ---")

        coverage = conn.execute("""
            SELECT
                relationship_status,
                identity_status,
                COUNT(*) AS identity_count
            FROM v_unified_relationships
            WHERE batch_id = ?
            GROUP BY
                relationship_status,
                identity_status
            ORDER BY
                relationship_status,
                identity_status
        """, (batch_id,)).fetchall()

        for row in coverage:
            print(dict(row))

        print("\n--- CARDINALITY VALIDATION ---")

        duplicates = conn.execute("""
            SELECT
                batch_id,
                username,
                COUNT(*) AS record_count
            FROM v_unified_relationships
            WHERE batch_id = ?
            GROUP BY batch_id, username
            HAVING COUNT(*) > 1
        """, (batch_id,)).fetchall()

        print(f"Duplicate identities: {len(duplicates)}")

        print("\n--- SOURCE RECONCILIATION ---")

        source = conn.execute("""
            SELECT
                COUNT(DISTINCT LOWER(TRIM(username)))
                    AS total_identities,

                SUM(
                    CASE
                        WHEN relationship_type = 'follower'
                        THEN 1 ELSE 0
                    END
                ) AS followers,

                SUM(
                    CASE
                        WHEN relationship_type = 'following'
                        THEN 1 ELSE 0
                    END
                ) AS following

            FROM export_relationships

            WHERE batch_id = ?
        """, (batch_id,)).fetchone()

        reconciled = (
                summary["total_identities"]
                == source["total_identities"]

                and summary["followers"]
                == (source["followers"] or 0)

                and summary["following"]
                == (source["following"] or 0)

                and summary["total_identities"]
                == (
                        summary["followers"]
                        + summary["following"]
                        - summary["mutual"]
                )

                and len(duplicates) == 0
        )

        print(
            "Relationship reconciliation:",
            "PASS" if reconciled else "FAIL"
        )

    finally:

        conn.close()


if __name__ == "__main__":
    main()
