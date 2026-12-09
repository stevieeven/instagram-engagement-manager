from src.dashboard_data import load_audience

from src.classification_policy import DEFAULT_POLICY

from src.curation import classify_audience

from src.review_analytics import (
    get_review_queue,
    calculate_review_metrics,
)

from src.review import get_review_decisions

def main():

    print("\n=== REVIEW ANALYTICS INSPECTION ===")

    audience = load_audience(
        DEFAULT_POLICY.lookback_days
    )

    classified = classify_audience(
        audience,
        policy=DEFAULT_POLICY,
    )

    queue = get_review_queue(classified)

    metrics = calculate_review_metrics(classified)

    print("\n--- AUDIENCE DATASET ---")

    print(f"Total accounts: {len(audience)}")

    print(
        "Duplicate usernames:",
        audience["username"].duplicated().sum(),
    )

    print("\n--- REVIEW METRICS ---")

    for key, value in metrics.items():

        print(f"{key:<25} {value}")

    print("\n--- PERSISTED DECISIONS ---")

    decisions = get_review_decisions()

    print(f"Saved decisions: {len(decisions)}")

    print("\n--- SAMPLE REVIEW QUEUE ---")

    columns = [
        "username",
        "curation_status",
        "review_decision",
        "review_notes",
    ]

    print(
        queue[columns]
        .head(10)
        .to_string(index=False)
    )

    print("\n--- RECONCILIATION ---")

    reconciled = (
            metrics["pending"]
            + metrics["keep"]
            + metrics["remove_candidates"]
            + metrics["deferred"]
    )

    assert reconciled == metrics["total_candidates"]

    assert not audience["username"].duplicated().any()

    print("Review reconciliation: PASS")

    print("Audience cardinality: PASS")

if __name__ == "__main__":

    main()