
from pathlib import Path

from src.export_parser import (
    parse_followers,
    parse_following
)


EXPORT_ROOT = (
        Path(__file__).resolve().parent
        / "data"
        / "exports"
        / "instagram-export"
        / "connections"
        / "followers_and_following"
)


def main():

    print("\n=== EXPORT RELATIONSHIP VALIDATION ===")

    follower_files = sorted(
        EXPORT_ROOT.glob("followers_*.json")
    )

    if not follower_files:
        raise FileNotFoundError("No follower files found.")

    followers = []

    for path in follower_files:
        records = parse_followers(path)
        followers.extend(records)

        print(f"{path.name}: {len(records)} records")

    following = parse_following(
        EXPORT_ROOT / "following.json"
    )

    follower_names = {
        record.username for record in followers
    }

    following_names = {
        record.username for record in following
    }

    mutual = follower_names & following_names

    followers_only = follower_names - following_names

    following_only = following_names - follower_names

    print("\n--- SOURCE QUALITY ---")

    print(f"Follower records: {len(followers)}")
    print(f"Unique followers: {len(follower_names)}")
    print(
        f"Duplicate followers: "
        f"{len(followers) - len(follower_names)}"
    )

    print(f"\nFollowing records: {len(following)}")
    print(f"Unique following: {len(following_names)}")
    print(
        f"Duplicate following: "
        f"{len(following) - len(following_names)}"
    )

    print("\n--- RELATIONSHIP ANALYSIS ---")

    print(f"Mutual relationships: {len(mutual)}")
    print(f"Followers you don't follow: {len(followers_only)}")
    print(f"Following who don't follow you: {len(following_only)}")

    print("\n--- RECONCILIATION ---")

    print(
        "Follower reconciliation:",
        "PASS" if (
                len(mutual) + len(followers_only)
                == len(follower_names)
        ) else "FAIL"
    )

    print(
        "Following reconciliation:",
        "PASS" if (
                len(mutual) + len(following_only)
                == len(following_names)
        ) else "FAIL"
    )


if __name__ == "__main__":
    main()
