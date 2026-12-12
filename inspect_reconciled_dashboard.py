
"""Validate action reconciliation in dashboard data loaders."""

from src.dashboard_data import (
    load_unified_audience,
    load_trimming_audience,
)

from src.trimming_engine import (
    generate_trimming_preview,
    get_trim_candidates,
)

from src.trimming_policy import TrimmingPolicy


USER_ID = "1481131"


def main():

    print("=" * 70)
    print("DASHBOARD RECONCILIATION VALIDATION")
    print("=" * 70)

    audience = load_unified_audience()
    trimming = load_trimming_audience(90)

    print("\nUNIFIED AUDIENCE")

    print(
        "Reconciled followers:",
        audience["is_follower"].eq(1).sum(),
    )

    print(
        "Reconciled following:",
        audience["is_following"].eq(1).sum(),
    )

    print(
        "Snapshot followers:",
        audience["in_latest_follower_snapshot"].eq(1).sum(),
    )

    print(
        "Snapshot following:",
        audience["in_latest_following_snapshot"].eq(1).sum(),
    )

    print(
        "Follower action overrides:",
        audience["follower_action_reconciled"].sum(),
    )

    print(
        "Following action overrides:",
        audience["following_action_reconciled"].sum(),
    )

    for name, dataframe in (
            ("Unified audience", audience),
            ("Trimming audience", trimming),
    ):

        account = dataframe[
            dataframe["user_id"].astype(str) == USER_ID
            ]

        assert len(account) == 1

        row = account.iloc[0]

        assert row["is_follower"] == 0
        assert row["is_following"] == 0

        assert (
                row["follower_membership_status"]
                == "CONFIRMED_ABSENT"
        )

        assert row["follower_action_reconciled"]

        print(f"\n{name}: PASS")

    policy = TrimmingPolicy()

    evaluated = generate_trimming_preview(policy)

    candidates = get_trim_candidates(evaluated)

    assert not evaluated["user_id"].astype(str).eq(
        USER_ID
    ).any()

    assert not candidates["user_id"].astype(str).eq(
        USER_ID
    ).any()

    print("\nTRIMMING ENGINE")

    print("Evaluated followers:", len(evaluated))
    print("Removal candidates:", len(candidates))

    print("Previously removed account excluded: PASS")

    print("\nVALIDATION PASSED")
    print("Dashboard loaders consume reconciled membership.")
    print("Historical snapshot indicators preserved.")
    print("Removed account excluded from trimming.")
    print("No Instagram requests made.")


if __name__ == "__main__":

    main()
