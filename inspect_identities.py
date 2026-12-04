
from src.database import get_connection


def main():

    conn = get_connection()

    try:

        print("\n=== IDENTITY RESOLUTION PROFILING ===")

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

        print("\n--- SOURCE POPULATIONS ---")

        api_users = conn.execute("""
            SELECT COUNT(*)
            FROM users
        """).fetchone()[0]

        export_users = conn.execute("""
            SELECT COUNT(DISTINCT username)
            FROM export_relationships
            WHERE batch_id = ?
        """, (batch_id,)).fetchone()[0]

        print(f"API users: {api_users}")
        print(f"Export users: {export_users}")

        print("\n--- API USERNAME QUALITY ---")

        duplicates = conn.execute("""
            SELECT COUNT(*)
            FROM (
                SELECT LOWER(TRIM(username))
                FROM users
                GROUP BY LOWER(TRIM(username))
                HAVING COUNT(*) > 1
            )
        """).fetchone()[0]

        print(f"Duplicate username groups: {duplicates}")

        print("\n--- IDENTITY MATCH RESULTS ---")

        results = conn.execute("""
            WITH export_users AS (

                SELECT DISTINCT
                    LOWER(TRIM(username)) AS username

                FROM export_relationships

                WHERE batch_id = ?

            ),

            candidates AS (

                SELECT
                    e.username,
                    COUNT(u.user_id) AS candidate_count

                FROM export_users e

                LEFT JOIN users u
                    ON e.username =
                       LOWER(TRIM(u.username))

                GROUP BY e.username

            )

            SELECT

                COUNT(*) AS total,

                SUM(
                    CASE WHEN candidate_count = 1
                    THEN 1 ELSE 0 END
                ) AS matched,

                SUM(
                    CASE WHEN candidate_count = 0
                    THEN 1 ELSE 0 END
                ) AS unmatched,

                SUM(
                    CASE WHEN candidate_count > 1
                    THEN 1 ELSE 0 END
                ) AS ambiguous

            FROM candidates
        """, (batch_id,)).fetchone()

        total = results["total"]
        matched = results["matched"] or 0
        unmatched = results["unmatched"] or 0
        ambiguous = results["ambiguous"] or 0

        print(f"Total export identities: {total}")
        print(f"Matched: {matched}")
        print(f"Unmatched: {unmatched}")
        print(f"Ambiguous: {ambiguous}")

        match_rate = (
            matched / total * 100
            if total else 0
        )

        print(f"Identity match rate: {match_rate:.2f}%")

        print("\n--- MATCHES BY RELATIONSHIP TYPE ---")

        relationships = conn.execute("""
            WITH candidates AS (

                SELECT
                    LOWER(TRIM(username)) AS username,
                    COUNT(*) AS candidate_count

                FROM users

                GROUP BY LOWER(TRIM(username))

            )

            SELECT
                r.relationship_type,

                COUNT(*) AS total,

                SUM(
                    CASE WHEN c.candidate_count = 1
                    THEN 1 ELSE 0 END
                ) AS matched,

                SUM(
                    CASE WHEN c.candidate_count IS NULL
                    THEN 1 ELSE 0 END
                ) AS unmatched,

                SUM(
                    CASE WHEN c.candidate_count > 1
                    THEN 1 ELSE 0 END
                ) AS ambiguous

            FROM export_relationships r

            LEFT JOIN candidates c
                ON LOWER(TRIM(r.username)) = c.username

            WHERE r.batch_id = ?

            GROUP BY r.relationship_type

            ORDER BY r.relationship_type
        """, (batch_id,)).fetchall()

        for row in relationships:
            print(dict(row))

        print("\n--- IDENTITY RECONCILIATION ---")

        reconciled = (
                matched + unmatched + ambiguous == total
        )

        print(
            "Identity reconciliation:",
            "PASS" if reconciled else "FAIL"
        )

    finally:

        conn.close()


if __name__ == "__main__":
    main()
