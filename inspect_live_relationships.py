
"""Inspect multiple live relationships without modifying them."""

import argparse
import json

from src.instagram_client import authenticate_existing_session


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "user_ids",
        nargs="+",
        help="Instagram account IDs",
    )

    args = parser.parse_args()

    user_ids = list(dict.fromkeys(args.user_ids))

    if not all(user_id.isdigit() for user_id in user_ids):
        raise ValueError("Numeric user IDs are required.")

    print("=" * 70)
    print("MULTI-ACCOUNT RELATIONSHIP INSPECTION")
    print("=" * 70)

    client = authenticate_existing_session()

    if str(client.user_id) in user_ids:
        raise ValueError("Cannot inspect your own relationship.")

    relationships = client.user_friendships_v1(user_ids)

    returned_ids = set()

    for relationship in relationships:

        returned_ids.add(str(relationship.user_id))

        print("\nRelationship response:")

        print(json.dumps(
            relationship.model_dump(mode="json"),
            indent=2,
        ))

        print("Explicitly supplied fields:")
        print(sorted(relationship.model_fields_set))

    missing_ids = set(user_ids) - returned_ids

    print("\n" + "=" * 70)
    print("LOOKUP SUMMARY")
    print("=" * 70)

    print(f"Requested accounts: {len(user_ids)}")
    print(f"Returned relationships: {len(relationships)}")
    print(f"Missing accounts: {len(missing_ids)}")

    if missing_ids:
        print(f"Missing IDs: {sorted(missing_ids)}")

    print("\nNo relationships modified.")


if __name__ == "__main__":

    main()
