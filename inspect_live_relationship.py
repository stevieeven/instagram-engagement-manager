
"""Inspect a live Instagram relationship without modifying it."""

import argparse
import json

from src.instagram_client import authenticate_existing_session


def main():

    parser = argparse.ArgumentParser(
        description="Inspect a live Instagram relationship."
    )

    parser.add_argument(
        "user_id",
        help="Stable Instagram account ID",
    )

    args = parser.parse_args()

    user_id = args.user_id.strip()

    if not user_id.isdigit():

        raise ValueError(
            "A numeric Instagram user ID is required."
        )

    print("=" * 70)
    print("LIVE RELATIONSHIP INSPECTION")
    print("=" * 70)

    print("\nAuthenticating using existing session...")

    client = authenticate_existing_session()

    if str(client.user_id) == user_id:

        raise ValueError(
            "Cannot inspect your own account relationship."
        )

    print("Authentication successful.")

    print(f"\nInspecting account: {user_id}")

    relationship = client.user_friendship_v1(user_id)

    if relationship is None:

        print("\nRelationship lookup unsuccessful.")
        print("Membership remains unknown.")
        print("Stopping inspection.")

        return

    print("\nRelationship response:")

    print(
        json.dumps(
            relationship.model_dump(mode="json"),
            indent=2,
        )
    )

    following = getattr(
        relationship,
        "following",
        None,
    )

    followed_by = getattr(
        relationship,
        "followed_by",
        None,
    )

    print("\n" + "-" * 70)
    print("RELATIONSHIP SUMMARY")
    print("-" * 70)

    print(f"You follow this account: {following}")
    print(f"This account follows you: {followed_by}")

    if following is True and followed_by is True:

        status = "MUTUAL"

    elif following is True and followed_by is False:

        status = "FOLLOWING_ONLY"

    elif following is False and followed_by is True:

        status = "FOLLOWER_ONLY"

    elif following is False and followed_by is False:

        status = "NO_RELATIONSHIP"

    else:

        status = "UNKNOWN"

    print(f"Relationship status: {status}")

    print("\nExplicitly supplied relationship fields:")

    print(sorted(relationship.model_fields_set))

    print("\n" + "=" * 70)
    print("INSPECTION COMPLETE")
    print("No relationships modified.")
    print("=" * 70)


if __name__ == "__main__":

    main()
