
import argparse

from src.database import initialize_database
from src.instagram_client import authenticate

from inspect_database import main as inspect_db

from src.ingestion import (
    ingest_followers,
    ingest_media,
    ingest_post_engagement,
    ingest_story_engagement,
    ingest_follower_snapshot
)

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
            "all",
            "inspect"
        ],
        help="Pipeline component to execute"
    )

    parser.add_argument(
        "--followers",
        type=positive_int,
        default=20,
        help="Number of followers to retrieve"
    )

    parser.add_argument(
        "--posts",
        type=positive_int,
        default=5,
        help="Number of posts to retrieve"
    )

    parser.add_argument(
        "--engagement-posts",
        type=positive_int,
        default=1,
        help="Number of posts to collect engagement for"
    )

    return parser.parse_args()


def main():

    args = parse_args()

    print("\n=== Instagram Engagement Manager ===\n")

    initialize_database()

    # Local inspection does not require authentication
    if args.command == "inspect":
        inspect_db()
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

    print("\n=== INGESTION SUMMARY ===")

    for source, count in results.items():
        print(f"{source:<25} {count:>8}")

    print("\nPipeline execution complete.")


if __name__ == "__main__":
    main()
