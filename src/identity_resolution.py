
from datetime import datetime, timezone

from src.database import get_connection


def resolve_identities(batch_id: int | None = None) -> int:

    print("\n=== IDENTITY RESOLUTION ===")

    conn = get_connection()

    try:

        with conn:

            conn.execute("BEGIN IMMEDIATE")

            # ----------------------------------------
            # SELECT EXPORT BATCH
            # ----------------------------------------

            if batch_id is None:

                batch = conn.execute("""
                    SELECT batch_id
                    FROM export_batches
                    WHERE status = 'SUCCESS'
                    ORDER BY batch_id DESC
                    LIMIT 1
                """).fetchone()

            else:

                batch = conn.execute("""
                    SELECT batch_id
                    FROM export_batches
                    WHERE batch_id = ?
                      AND status = 'SUCCESS'
                """, (batch_id,)).fetchone()

            if not batch:

                raise ValueError(
                    "No eligible export batch found."
                )

            batch_id = batch["batch_id"]

            print(f"Export batch: {batch_id}")

            resolved_at = datetime.now(
                timezone.utc
            ).isoformat()

            # ----------------------------------------
            # RESOLVE SOURCE IDENTITIES
            # ----------------------------------------

            identities = conn.execute("""
                WITH export_identities AS (

                    SELECT DISTINCT
                        LOWER(TRIM(username)) AS username

                    FROM export_relationships

                    WHERE batch_id = ?

                ),

                candidates AS (

                    SELECT
                        e.username,

                        COUNT(u.user_id)
                            AS candidate_count,

                        CASE
                            WHEN COUNT(u.user_id) = 1
                            THEN MIN(u.user_id)
                            ELSE NULL
                        END AS user_id

                    FROM export_identities e

                    LEFT JOIN users u
                        ON e.username =
                           LOWER(TRIM(u.username))

                    GROUP BY e.username

                )

                SELECT
                    username,
                    user_id,
                    candidate_count,

                    CASE
                        WHEN candidate_count = 1
                        THEN 'MATCHED'

                        WHEN candidate_count = 0
                        THEN 'UNMATCHED'

                        ELSE 'AMBIGUOUS'
                    END AS resolution_status

                FROM candidates

                ORDER BY username

            """, (batch_id,)).fetchall()

            print(
                f"Source identities: {len(identities)}"
            )

            # ----------------------------------------
            # PERSIST IDENTITY MAPPINGS
            # ----------------------------------------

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

                VALUES (?, ?, ?, ?, ?, ?, ?)

                ON CONFLICT (
                    batch_id,
                    export_username
                )

                DO UPDATE SET

                    user_id = excluded.user_id,

                    resolution_status =
                        excluded.resolution_status,

                    resolution_method =
                        excluded.resolution_method,

                    candidate_count =
                        excluded.candidate_count,

                    resolved_at =
                        excluded.resolved_at

            """, [

                (
                    batch_id,
                    row["username"],
                    row["user_id"],
                    row["resolution_status"],
                    "normalized_username",
                    row["candidate_count"],
                    resolved_at
                )

                for row in identities

            ])

            # ----------------------------------------
            # SOURCE-TO-TARGET RECONCILIATION
            # ----------------------------------------

            persisted_count = conn.execute("""
                SELECT COUNT(*)
                FROM identity_mappings
                WHERE batch_id = ?
            """, (batch_id,)).fetchone()[0]

            if persisted_count != len(identities):

                raise RuntimeError(
                    "Identity mapping count mismatch."
                )

            # ----------------------------------------
            # RESOLUTION METRICS
            # ----------------------------------------

            summary = conn.execute("""
                SELECT
                    resolution_status,
                    COUNT(*) AS identity_count

                FROM identity_mappings

                WHERE batch_id = ?

                GROUP BY resolution_status

            """, (batch_id,)).fetchall()

            counts = {
                row["resolution_status"]:
                    row["identity_count"]
                for row in summary
            }

            matched = counts.get("MATCHED", 0)

            unmatched = counts.get("UNMATCHED", 0)

            ambiguous = counts.get("AMBIGUOUS", 0)

            total = matched + unmatched + ambiguous

            if total != persisted_count:

                raise RuntimeError(
                    "Resolution status count mismatch."
                )

            match_rate = (
                matched / total * 100
                if total else 0
            )

        # Transaction successfully committed.

        print("\n--- RESOLUTION SUMMARY ---")

        print(f"Matched: {matched}")
        print(f"Unmatched: {unmatched}")
        print(f"Ambiguous: {ambiguous}")
        print(f"Total mappings: {total}")
        print(f"Match rate: {match_rate:.2f}%")

        print("\nIdentity reconciliation: PASS")
        print("Transaction status: COMMITTED")

        return persisted_count

    finally:

        conn.close()
