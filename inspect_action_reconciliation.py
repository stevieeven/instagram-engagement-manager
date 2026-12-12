
"""Inspect membership reconciliation without modifying data."""

from src.dashboard_data import load_unified_audience

from src.action_reconciliation import (
    load_verified_relationship_evidence,
    reconcile_audience,
)


USER_ID = "1481131"

COLUMNS = [
    "username",
    "user_id",
    "is_follower",
    "is_following",
    "is_mutual",
    "follower_membership_status",
    "following_membership_status",
    "in_latest_follower_snapshot",
    "in_latest_following_snapshot",
]


def main():

    print("=" * 70)
    print("ACTION HISTORY RECONCILIATION")
    print("=" * 70)

    audience = load_unified_audience()

    evidence = load_verified_relationship_evidence()

    reconciled = reconcile_audience(
        audience,
        evidence,
    )

    before = audience[
        audience["user_id"].astype(str) == USER_ID
        ]

    after = reconciled[
        reconciled["user_id"].astype(str) == USER_ID
        ]

    print("\nVERIFIED EVIDENCE")
    print(evidence.to_string(index=False))

    print("\nBEFORE RECONCILIATION")
    print(before[COLUMNS].T.to_string())

    print("\nAFTER RECONCILIATION")

    reconciliation_columns = [
        "follower_action_reconciled",
        "following_action_reconciled",
        "follower_action_id",
        "following_action_id",
        "follower_action_verified_at",
        "following_action_verified_at",
    ]

    print(
        after[
            COLUMNS + reconciliation_columns
            ].T.to_string()
    )

    print("\nAUDIENCE IMPACT")

    print(
        "Followers before:",
        audience["is_follower"].eq(1).sum(),
    )

    print(
        "Followers after:",
        reconciled["is_follower"].eq(1).sum(),
    )

    print(
        "Following before:",
        audience["is_following"].eq(1).sum(),
    )

    print(
        "Following after:",
        reconciled["is_following"].eq(1).sum(),
    )

    assert len(before) == 1
    assert len(after) == 1

    assert after.iloc[0]["is_follower"] == 0
    assert after.iloc[0]["is_following"] == 0
    assert after.iloc[0]["is_mutual"] == 0

    assert (
            after.iloc[0]["follower_membership_status"]
            == "CONFIRMED_ABSENT"
    )

    assert len(audience) == len(reconciled)

    assert audience["in_latest_follower_snapshot"].equals(
        reconciled["in_latest_follower_snapshot"]
    )

    assert audience["in_latest_following_snapshot"].equals(
        reconciled["in_latest_following_snapshot"]
    )

    print("\nVALIDATION PASSED")
    print("Historical evidence preserved.")
    print("Current membership reconciled.")
    print("No database records modified.")
    print("No Instagram requests made.")


if __name__ == "__main__":

    main()
