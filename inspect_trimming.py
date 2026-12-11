
from pprint import pprint

from src.trimming_policy import TrimmingPolicy

from src.trimming_engine import (
    generate_trimming_preview,
    get_trim_candidates,
    calculate_trimming_metrics,
)


def main():

    policy = TrimmingPolicy()

    print("\nAUDIENCE TRIMMING PREVIEW")
    print("=" * 60)

    print("\nPOLICY")
    print("-" * 60)

    pprint(policy)

    evaluated = generate_trimming_preview(policy)

    candidates = get_trim_candidates(evaluated)

    metrics = calculate_trimming_metrics(evaluated)

    print("\nTRIMMING METRICS")
    print("-" * 60)

    pprint(metrics)

    print("\nCANDIDATE SAMPLE")
    print("-" * 60)

    columns = [
        "username",
        "observed_engagements",
        "trim_status",
        "requires_reciprocal_verification",
        "trim_reason",
    ]

    print(
        candidates[columns]
        .head(10)
        .to_string(index=False)
    )

    print("\nCLASSIFICATION DISTRIBUTION")
    print("-" * 60)

    print(
        evaluated["trim_status"].value_counts()
    )

    assert metrics["total_evaluated"] == (
            metrics["candidates"]
            + metrics["retained"]
            + metrics["protected"]
            + metrics["unknown"]
    )

    assert not candidates["user_id"].duplicated().any()

    assert candidates["observed_engagements"].le(
        policy.max_observed_engagements
    ).all()

    print("\nVALIDATION: PASS")
    print("No Instagram relationships modified.")


if __name__ == "__main__":

    main()
