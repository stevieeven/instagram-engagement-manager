from src.dashboard_data import (
    load_unified_audience,
    calculate_unified_metrics,
    load_latest_snapshot,
)


def main():

    print("\n=== UNIFIED DASHBOARD DATA ===")

    df = load_unified_audience()

    metrics = calculate_unified_metrics(df)

    print("\n--- AUDIENCE METRICS ---")

    for key, value in metrics.items():

        print(f"{key:<32} {value}")

    for relationship in ("followers", "following"):

        print(
            f"\n--- {relationship.upper()} SNAPSHOT ---"
        )

        snapshot = load_latest_snapshot(relationship)

        if snapshot is None:

            print("No snapshot available")

            continue

        for key, value in snapshot.items():

            print(f"{key:<32} {value}")

    print("\n--- VALIDATION ---")

    assert metrics["total_accounts"] == (
            metrics["stable_identities"]
            + metrics["unresolved_identities"]
    )

    print("Identity reconciliation: PASS")

    assert metrics["unique_live_accounts"] == (
            metrics["observed_follower_only"]
            + metrics["observed_following_only"]
            + metrics["observed_mutual"]
    )

    print("Live relationship reconciliation: PASS")

    assert metrics["total_accounts"] == (
            metrics["export_and_live"]
            + metrics["export_only"]
            + metrics["live_only"]
    )

    print("Source reconciliation: PASS")

    assert metrics["total_accounts"] == (
            metrics["unique_live_accounts"]
            + metrics["not_observed"]
    )

    print("Audience reconciliation: PASS")

    print("\nUnified dashboard validation: PASS")


if __name__ == "__main__":

    main()