import argparse

from src.database import initialize_database
from src.instagram_client import authenticate
from src.export_ingestion import ingest_export

from inspect_database import main as inspect_db
from inspect_identities import main as inspect_ids
from inspect_relationships import main as inspect_relationships
from src.ingestion import (
    ingest_followers,
    ingest_media,
    ingest_post_engagement,
    ingest_story_engagement,
    ingest_follower_snapshot,
    ingest_following_snapshot
)
from inspect_engagement import main as inspect_engagement
from inspect_unified_engagement import main as inspect_unified_engagement
from src.identity_resolution import resolve_identities
from src.refresh import refresh_audience


def positive_int(value: str) -> int:

    number = int(value)

    if number <= 0:
        raise argparse.ArgumentTypeError(
            "Value must be greater than zero."
        )

    return number


def parse_args():

    parser = argparse.ArgumentParser(
        description="Instagram Engagement Manager"
    )

    parser.add_argument(
        "command",
        choices=[
            "followers",
            "follower-snapshot",
            "media",
            "post-engagement",
            "story-engagement",
            "import-export",
            "inspect-identities",
            "resolve-identities",
            "all",
            "inspect",
            "inspect-relationships",
            "inspect-engagement",
            "inspect-unified-engagement",
            "refresh",
            "following-snapshot"
        ],
        help="Pipeline component to execute"
    )

    parser.add_argument(
        "--followers",
        type=positive_int,
        default=None,
        help="Number of followers to retrieve"
    )

    parser.add_argument(
        "--following",
        type=positive_int,
        default=None,
        help="Maximum following accounts to retrieve",
    )

    parser.add_argument(
        "--posts",
        type=positive_int,
        default=None,
        help="Number of posts to retrieve"
    )

    parser.add_argument(
        "--engagement-posts",
        type=positive_int,
        default=None,
        help="Number of posts to collect engagement for"
    )

    args = parser.parse_args()

    if args.followers is None:

        args.followers = (
            800 if args.command == "refresh" else 20
        )

    if args.following is None:

        args.following = (
            1000 if args.command == "refresh" else 20
        )

    if args.posts is None:

        args.posts = 5

    if args.engagement_posts is None:

        args.engagement_posts = (
            3 if args.command == "refresh" else 1
        )

    return args


def main():

    args = parse_args()

    print("\n=== Instagram Engagement Manager ===\n")

    initialize_database()

    # ----------------------------------------
    # LOCAL OPERATIONS
    # No Instagram authentication required
    # ----------------------------------------

    if args.command == "inspect":

        inspect_db()
        return

    if args.command == "import-export":

        ingest_export()
        return

    if args.command == "inspect-identities":

        inspect_ids()
        return

    if args.command == "resolve-identities":

        resolve_identities()
        return

    if args.command == "inspect-relationships":

        inspect_relationships()
        return

    if args.command == "inspect-engagement":

        inspect_engagement()
        return

    if args.command == "inspect-unified-engagement":

        inspect_unified_engagement()
        return

    # ----------------------------------------
    # REMOTE OPERATIONS
    # Instagram authentication required
    # ----------------------------------------

    if args.command == "refresh":

        refresh_audience(
            followers=args.followers,
            following=args.following,
            posts=args.posts,
            engagement_posts=args.engagement_posts,
        )

        return

    client = authenticate()

    print(f"Authenticated user ID: {client.user_id}")

    results = {}

    if args.command in ("followers", "all"):

        results["Followers"] = ingest_followers(
            client,
            amount=args.followers
        )

    if args.command == "follower-snapshot":

        results["Follower snapshot"] = (
            ingest_follower_snapshot(
                client,
                amount=args.followers
            )
        )

    if args.command == "following-snapshot":

        results["Following snapshot"] = (
            ingest_following_snapshot(
                client,
                amount=args.following,
            )
        )

    if args.command in ("media", "all"):

        results["Posts and reels"] = ingest_media(
            client,
            source="posts",
            amount=args.posts
        )

    # Story engagement also discovers active stories
    if args.command == "media":

        results["Stories"] = ingest_media(
            client,
            source="stories"
        )

    if args.command in ("post-engagement", "all"):

        results["Post engagement"] = (
            ingest_post_engagement(
                client,
                amount=args.engagement_posts
            )
        )

    if args.command in ("story-engagement", "all"):

        results["Story engagement"] = (
            ingest_story_engagement(client)
        )

    # ----------------------------------------
    # EXECUTION SUMMARY
    # ----------------------------------------

    print("\n=== INGESTION SUMMARY ===")

    for source, count in results.items():

        print(f"{source:<25} {count:>8}")

    print("\nPipeline execution complete.")


if __name__ == "__main__":
    main()
