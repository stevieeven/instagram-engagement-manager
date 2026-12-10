from src.database import get_connection


def print_section(title):

    print(f"\n=== {title.upper()} ===")


def print_rows(rows, limit=15):

    if not rows:
        print("No records found.")
        return

    for row in rows[:limit]:
        print(dict(row))

    if len(rows) > limit:
        print(f"... {len(rows) - limit} additional records")


def inspect_audience_reconciliation():

    conn = get_connection()

    try:

        # Enforce read-only behavior for this connection.
        conn.execute("PRAGMA query_only = ON")

        batch = conn.execute("""
            SELECT *
            FROM export_batches
            WHERE status = 'SUCCESS'
            ORDER BY batch_id DESC
            LIMIT 1
        """).fetchone()

        snapshot = conn.execute("""
            SELECT *
            FROM follower_snapshots
            WHERE status IN ('SUCCESS', 'PARTIAL')
            ORDER BY snapshot_id DESC
            LIMIT 1
        """).fetchone()

        if batch is None:
            raise RuntimeError(
                "No successful export batch found."
            )

        if snapshot is None:
            raise RuntimeError(
                "No usable follower snapshot found."
            )

        batch_id = batch["batch_id"]
        snapshot_id = snapshot["snapshot_id"]

        print_section("Source metadata")

        print(f"Export batch: {batch_id}")
        print(f"Export imported: {batch['imported_at']}")
        print(f"Snapshot ID: {snapshot_id}")
        print(f"Snapshot status: {snapshot['status']}")
        print(f"Snapshot complete: {snapshot['is_complete']}")
        print(f"Expected followers: {snapshot['expected_count']}")
        print(f"Retrieved followers: {snapshot['retrieved_count']}")

        # Retrieve exported followers and resolved identities.

        exported = conn.execute("""
            SELECT
                username,
                user_id,
                identity_status,
                follower_since,
                is_mutual
            FROM v_unified_relationships
            WHERE batch_id = ?
              AND is_follower = 1
        """, (batch_id,)).fetchall()

        # Retrieve members of the latest live snapshot.

        live = conn.execute("""
            SELECT
                sm.user_id,
                u.username,
                f.first_seen_at,
                f.is_whitelisted
            FROM follower_snapshot_members sm
            JOIN users u
                ON sm.user_id = u.user_id
            JOIN followers f
                ON sm.user_id = f.user_id
            WHERE sm.snapshot_id = ?
        """, (snapshot_id,)).fetchall()

        exported_by_id = {}

        for row in exported:

            if (
                    row["identity_status"] == "MATCHED"
                    and row["user_id"] is not None
            ):

                exported_by_id.setdefault(
                    row["user_id"], []
                ).append(row)

        live_by_id = {
            row["user_id"]: row
            for row in live
        }

        exported_ids = set(exported_by_id)
        live_ids = set(live_by_id)

        matched_ids = exported_ids & live_ids

        export_only_ids = exported_ids - live_ids

        live_only_ids = live_ids - exported_ids

        unresolved = [
            row
            for row in exported
            if row["identity_status"] != "MATCHED"
               or row["user_id"] is None
        ]

        duplicate_identity_mappings = {
            user_id: rows
            for user_id, rows in exported_by_id.items()
            if len(rows) > 1
        }

        print_section("Audience reconciliation")

        metrics = {
            "Exported follower records": len(exported),
            "Resolved export follower IDs": len(exported_ids),
            "Unresolved export records": len(unresolved),
            "Live snapshot followers": len(live_ids),
            "Matched follower IDs": len(matched_ids),
            "Export-only follower IDs": len(export_only_ids),
            "Live-only follower IDs": len(live_only_ids),
            "Duplicate identity mappings": len(
                duplicate_identity_mappings
            ),
        }

        for name, value in metrics.items():
            print(f"{name:<35} {value:>8}")

        print_section("Live-only followers")

        print_rows([
            live_by_id[user_id]
            for user_id in sorted(live_only_ids)
        ])

        print_section("Export-only followers")

        print_rows([
            row
            for user_id in sorted(export_only_ids)
            for row in exported_by_id[user_id]
        ])

        print_section("Unresolved export identities")

        print_rows(unresolved)

        # Compare usernames for matching stable identities.

        username_changes = []

        for user_id in sorted(matched_ids):

            live_username = live_by_id[user_id]["username"]

            for row in exported_by_id[user_id]:

                export_username = row["username"]

                if (
                        export_username.strip().lower()
                        != live_username.strip().lower()
                ):

                    username_changes.append({
                        "user_id": user_id,
                        "export_username": export_username,
                        "live_username": live_username,
                    })

        print_section("Username discrepancies")

        print(f"Discrepancies: {len(username_changes)}")

        print_rows(username_changes)

        # Check whether live-only IDs already exist elsewhere
        # in the export, such as following-only relationships.

        print_section("Live-only relationship context")

        relationship_rows = conn.execute("""
            SELECT
                user_id,
                username,
                relationship_status,
                is_follower,
                is_following
            FROM v_unified_relationships
            WHERE batch_id = ?
              AND identity_status = 'MATCHED'
        """, (batch_id,)).fetchall()

        existing_relationships = [
            row
            for row in relationship_rows
            if row["user_id"] in live_only_ids
        ]

        print(
            "Live-only IDs with existing export relationships: "
            f"{len(set(row['user_id'] for row in existing_relationships))}"
        )

        print_rows(existing_relationships)

        print_section("Validation")

        assert len(live) == len(live_ids)

        assert len(live_ids) == (
                len(matched_ids) + len(live_only_ids)
        )

        assert len(exported_ids) == (
                len(matched_ids) + len(export_only_ids)
        )

        assert len(exported) == (
                sum(len(rows) for rows in exported_by_id.values())
                + len(unresolved)
        )

        assert len(live_ids) == snapshot["retrieved_count"]

        print("Live snapshot reconciliation: PASS")
        print("Export identity reconciliation: PASS")
        print("Audience partition reconciliation: PASS")

        if duplicate_identity_mappings:
            print("Export identity uniqueness: WARNING")
        else:
            print("Export identity uniqueness: PASS")

        print("\nAudience profiling completed successfully.")

    finally:

        conn.close()


if __name__ == "__main__":

    inspect_audience_reconciliation()