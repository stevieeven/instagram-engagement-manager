from src.database import get_connection


def load_latest_snapshot(conn, direction):

    tables = {
        "followers": (
            "follower_snapshots",
            "follower_snapshot_members",
        ),
        "following": (
            "following_snapshots",
            "following_snapshot_members",
        ),
    }

    snapshot_table, member_table = tables[direction]

    snapshot = conn.execute(
        f"""
        SELECT *
        FROM {snapshot_table}
        WHERE status IN ('SUCCESS', 'PARTIAL')
        ORDER BY snapshot_id DESC
        LIMIT 1
        """
    ).fetchone()

    if snapshot is None:
        raise RuntimeError(
            f"No {direction} snapshot available"
        )

    members = conn.execute(
        f"""
        SELECT user_id
        FROM {member_table}
        WHERE snapshot_id = ?
        """,
        (snapshot["snapshot_id"],),
    ).fetchall()

    identities = {
        str(row["user_id"])
        for row in members
    }

    assert len(identities) == snapshot["retrieved_count"]

    return dict(snapshot), identities


def main():

    conn = get_connection()

    try:

        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")

        follower_snapshot, followers = (
            load_latest_snapshot(
                conn,
                "followers",
            )
        )

        following_snapshot, following = (
            load_latest_snapshot(
                conn,
                "following",
            )
        )

        mutual = followers & following

        follower_only = followers - following

        following_only = following - followers

        live_audience = followers | following

        print("\n=== LIVE RELATIONSHIP RECONCILIATION ===")

        print("\n--- SNAPSHOT METADATA ---")

        print(
            f"Follower snapshot: "
            f"{follower_snapshot['snapshot_id']}"
        )

        print(
            f"Follower snapshot completed: "
            f"{follower_snapshot['completed_at']}"
        )

        print(
            f"Following snapshot: "
            f"{following_snapshot['snapshot_id']}"
        )

        print(
            f"Following snapshot completed: "
            f"{following_snapshot['completed_at']}"
        )

        print("\n--- LIVE RELATIONSHIP COUNTS ---")

        metrics = {
            "Observed followers": len(followers),
            "Observed following": len(following),
            "Observed mutual": len(mutual),
            "Follower-only observed": len(follower_only),
            "Following-only observed": len(following_only),
            "Unique live identities": len(live_audience),
        }

        for label, count in metrics.items():

            print(f"{label:<30} {count:>8}")

        # Retrieve the latest successful export batch.

        batch = conn.execute(
            """
            SELECT MAX(batch_id)
            FROM export_batches
            WHERE status = 'SUCCESS'
            """
        ).fetchone()[0]

        if batch is None:
            raise RuntimeError(
                "No successful export batch available"
            )

        export_rows = conn.execute(
            """
            SELECT
                user_id,
                is_follower,
                is_following,
                identity_status
            FROM v_unified_relationships
            WHERE batch_id = ?
            """,
            (batch,),
        ).fetchall()

        export_followers = {
            str(row["user_id"])
            for row in export_rows
            if row["identity_status"] == "MATCHED"
               and row["user_id"] is not None
               and row["is_follower"] == 1
        }

        export_following = {
            str(row["user_id"])
            for row in export_rows
            if row["identity_status"] == "MATCHED"
               and row["user_id"] is not None
               and row["is_following"] == 1
        }

        export_identities = (
                export_followers | export_following
        )

        unresolved = sum(
            row["identity_status"] != "MATCHED"
            for row in export_rows
        )

        print("\n--- FOLLOWER RECONCILIATION ---")

        print(
            f"Export and live: "
            f"{len(export_followers & followers)}"
        )

        print(
            f"Export only: "
            f"{len(export_followers - followers)}"
        )

        print(
            f"Live only: "
            f"{len(followers - export_followers)}"
        )

        print("\n--- FOLLOWING RECONCILIATION ---")

        print(
            f"Export and live: "
            f"{len(export_following & following)}"
        )

        print(
            f"Export only: "
            f"{len(export_following - following)}"
        )

        print(
            f"Live only: "
            f"{len(following - export_following)}"
        )

        print("\n--- UNIFIED IDENTITY COVERAGE ---")

        print(
            f"Matched export identities: "
            f"{len(export_identities)}"
        )

        print(
            f"Unresolved export identities: "
            f"{unresolved}"
        )

        print(
            f"Export identities observed live: "
            f"{len(export_identities & live_audience)}"
        )

        print(
            f"Export identities not observed live: "
            f"{len(export_identities - live_audience)}"
        )

        print(
            f"Live identities absent from matched export: "
            f"{len(live_audience - export_identities)}"
        )

        print(
            f"Combined known stable identities: "
            f"{len(export_identities | live_audience)}"
        )

        print("\n--- VALIDATION ---")

        assert len(followers) == (
                len(mutual) + len(follower_only)
        )

        assert len(following) == (
                len(mutual) + len(following_only)
        )

        assert len(live_audience) == (
                len(mutual)
                + len(follower_only)
                + len(following_only)
        )

        assert not follower_only & following_only

        assert not mutual & follower_only

        assert not mutual & following_only

        print("Follower partition: PASS")
        print("Following partition: PASS")
        print("Audience cardinality: PASS")
        print("Relationship exclusivity: PASS")

        print("\nLive relationship reconciliation: PASS")

    finally:

        conn.close()


if __name__ == "__main__":
    main()