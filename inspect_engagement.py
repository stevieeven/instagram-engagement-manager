from src.database import get_connection


def main():

    conn = get_connection()

    try:

        print("\n=== ENGAGEMENT ANALYTICS ===")

        summary = conn.execute("""
            SELECT
                COUNT(*) AS engaged_users,
                COALESCE(SUM(total_engagements), 0)
                    AS total_engagements,
                COALESCE(SUM(post_likes), 0)
                    AS post_likes,
                COALESCE(SUM(post_comments), 0)
                    AS post_comments,
                COALESCE(SUM(story_likes), 0)
                    AS story_likes,
                COALESCE(SUM(story_replies), 0)
                    AS story_replies,
                COALESCE(SUM(timestamped_engagements), 0)
                    AS timestamped_engagements,
                COALESCE(SUM(untimestamped_engagements), 0)
                    AS untimestamped_engagements
            FROM v_engagement_summary
        """).fetchone()

        for key in summary.keys():
            print(f"{key:<30} {summary[key]:>8}")

        source_count = conn.execute("""
            SELECT COUNT(*)
            FROM engagement_events
        """).fetchone()[0]

        reconciled = (
                source_count == summary["total_engagements"]
        )

        print(
            "\nEngagement reconciliation:",
            "PASS" if reconciled else "FAIL"
        )

    finally:
        conn.close()


if __name__ == "__main__":
    main()