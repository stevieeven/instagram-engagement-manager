from src.dashboard_data import load_audience

from src.classification_policy import DEFAULT_POLICY

from src.curation import (
    classify_audience,
    calculate_curation_metrics,
)


def main():

    policy = DEFAULT_POLICY

    df = load_audience(
        lookback_days=policy.lookback_days
    )

    classified = classify_audience(
        df,
        policy=policy,
    )

    metrics = calculate_curation_metrics(
        classified
    )

    print("\n=== AUDIENCE CURATION ===")

    print("\n--- CLASSIFICATION POLICY ---")

    print("Lookback days:", policy.lookback_days)
    print("Grace period:", policy.new_follower_grace_days)
    print(
        "Protect mutuals:",
        policy.protect_mutual_relationships
    )
    print(
        "Protect whitelist:",
        policy.protect_whitelisted_accounts
    )

    print("\n--- CURATION SUMMARY ---")

    for key, value in metrics.items():
        print(f"{key:<25} {value}")

    print("\n--- CLASSIFICATION REASONS ---")

    print(
        classified.groupby(
            ["curation_status", "curation_reason"]
        ).size().to_string()
    )

    candidates = classified[
        classified["curation_status"]
        == "REVIEW_CANDIDATE"
        ]

    print("\n--- SAMPLE REVIEW CANDIDATES ---")

    print(
        candidates[
            [
                "username",
                "follower_since",
                "total_engagements",
                "curation_status",
                "curation_reason",
            ]
        ].head(10).to_string(index=False)
    )

    classified_count = (
            metrics["engaged"]
            + metrics["review_candidates"]
            + metrics["protected"]
            + metrics["unknown"]
    )

    print("\n--- VALIDATION ---")

    print("Source followers:", metrics["total_followers"])
    print("Classified followers:", classified_count)

    print(
        "Duplicate usernames:",
        classified["username"].duplicated().sum()
    )

    assert classified_count == metrics["total_followers"]
    assert not classified["username"].duplicated().any()

    print("Curation reconciliation: PASS")


if __name__ == "__main__":
    main()