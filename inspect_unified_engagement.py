
from src.database import get_connection


def main():

    conn = get_connection()

    try:

        print("\n=== UNIFIED ENGAGEMENT ANALYTICS ===")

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

        print(f"Export batch: {batch_id}")

        # ----------------------------------------
        # OVERALL EVIDENCE DISTRIBUTION
        # ----------------------------------------

        print("\n--- ENGAGEMENT EVIDENCE ---")

        rows = conn.execute("""
            SELECT
                engagement_evidence_status,
                COUNT(*) AS identity_count,
                SUM(total_engagements)
                    AS observed_engagements
            FROM v_unified_engagement
            WHERE batch_id = ?
            GROUP BY engagement_evidence_status
            ORDER BY engagement_evidence_status
        """, (batch_id,)).fetchall()

        for row in rows:
            print(dict(row))

        # ----------------------------------------
        # FOLLOWER ENGAGEMENT
        # ----------------------------------------

        print("\n--- FOLLOWER ENGAGEMENT ---")

        followers = conn.execute("""
            SELECT
                engagement_evidence_status,
                COUNT(*) AS follower_count,
                SUM(total_engagements)
                    AS observed_engagements
            FROM v_unified_engagement
            WHERE batch_id = ?
              AND is_follower = 1
            GROUP BY engagement_evidence_status
            ORDER BY engagement_evidence_status
        """, (batch_id,)).fetchall()

        for row in followers:
            print(dict(row))

        # ----------------------------------------
        # RELATIONSHIP AND ENGAGEMENT DISTRIBUTION
        # ----------------------------------------

        print("\n--- RELATIONSHIP ENGAGEMENT ---")

        relationships = conn.execute("""
            SELECT
                relationship_status,
                engagement_evidence_status,
                COUNT(*) AS identity_count
            FROM v_unified_engagement
            WHERE batch_id = ?
            GROUP BY
                relationship_status,
                engagement_evidence_status
            ORDER BY
                relationship_status,
                engagement_evidence_status
        """, (batch_id,)).fetchall()

        for row in relationships:
            print(dict(row))

        # ----------------------------------------
        # CARDINALITY VALIDATION
        # ----------------------------------------

        print("\n--- CARDINALITY VALIDATION ---")

        source_count = conn.execute("""
            SELECT COUNT(*)
            FROM v_unified_relationships
            WHERE batch_id = ?
        """, (batch_id,)).fetchone()[0]

        target_count = conn.execute("""
            SELECT COUNT(*)
            FROM v_unified_engagement
            WHERE batch_id = ?
        """, (batch_id,)).fetchone()[0]

        duplicates = conn.execute("""
            SELECT
                batch_id,
                username,
                COUNT(*) AS record_count
            FROM v_unified_engagement
            WHERE batch_id = ?
            GROUP BY batch_id, username
            HAVING COUNT(*) > 1
        """, (batch_id,)).fetchall()

        invalid_metrics = conn.execute("""
            SELECT COUNT(*)
            FROM v_unified_engagement
            WHERE batch_id = ?
              AND (
                  (
                      identity_status <> 'MATCHED'
                      AND total_engagements IS NOT NULL
                  )
                  OR
                  (
                      identity_status = 'MATCHED'
                      AND total_engagements IS NULL
                  )
              )
        """, (batch_id,)).fetchone()[0]

        print(f"Source identities: {source_count}")
        print(f"Target identities: {target_count}")
        print(f"Duplicate identities: {len(duplicates)}")
        print(f"Invalid engagement metrics: {invalid_metrics}")

        reconciled = (
                source_count == target_count
                and len(duplicates) == 0
                and invalid_metrics == 0
        )

        print(
            "\nUnified engagement reconciliation:",
            "PASS" if reconciled else "FAIL"
        )

    finally:
        conn.close()


if __name__ == "__main__":
    main()
