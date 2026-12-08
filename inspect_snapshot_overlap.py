
from src.database import get_connection


def inspect_snapshot_overlap():

    conn = get_connection()

    try:

        snapshots = conn.execute("""
            SELECT snapshot_id
            FROM follower_snapshots
            WHERE status IN ('SUCCESS', 'PARTIAL')
            ORDER BY snapshot_id DESC
            LIMIT 2
        """).fetchall()

        if len(snapshots) < 2:
            print("At least two snapshots are required.")
            return

        latest_id = snapshots[0]["snapshot_id"]
        previous_id = snapshots[1]["snapshot_id"]

        def get_members(snapshot_id):

            rows = conn.execute("""
                SELECT user_id
                FROM follower_snapshot_members
                WHERE snapshot_id = ?
            """, (snapshot_id,)).fetchall()

            return {row["user_id"] for row in rows}

        previous = get_members(previous_id)
        latest = get_members(latest_id)

        overlap = previous & latest
        new_members = latest - previous
        absent_members = previous - latest
        combined = previous | latest

        overlap_pct = (
            len(overlap) / len(latest) * 100
            if latest else 0
        )

        print("\n=== FOLLOWER SNAPSHOT OVERLAP ===")

        print(f"Previous snapshot: {previous_id}")
        print(f"Latest snapshot:   {latest_id}")

        print("\n--- MEMBERSHIP COMPARISON ---")

        print(f"Previous members:       {len(previous)}")
        print(f"Latest members:         {len(latest)}")
        print(f"Overlapping members:    {len(overlap)}")
        print(f"Newly sampled members:  {len(new_members)}")
        print(f"Not sampled again:      {len(absent_members)}")
        print(f"Combined unique users:  {len(combined)}")
        print(f"Overlap percentage:     {overlap_pct:.2f}%")

    finally:
        conn.close()


if __name__ == "__main__":
    inspect_snapshot_overlap()
