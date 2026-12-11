
"""Inspect following trimming and batch generation."""

from pprint import pprint

import pandas as pd

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
    FollowingSortOrder,
)

from src.trimming_engine import (
    generate_trimming_preview,
    calculate_trimming_metrics,
)

from src.trimming_batch import (
    rank_trim_candidates,
    select_trimming_batch,
    calculate_batch_metrics,
)


def main():

    policy = TrimmingPolicy(
        operation=TrimOperation.UNFOLLOW_ACCOUNTS,
        following_sort_order=FollowingSortOrder.OLDEST_FIRST,
    )

    print("\nFOLLOWING TRIMMING POLICY")
    print("=" * 60)

    pprint(policy)

    evaluated = generate_trimming_preview(policy)

    ranked = rank_trim_candidates(
        evaluated,
        policy=policy,
    )

    batch = select_trimming_batch(
        ranked,
        policy=policy,
        batch_number=1,
    )

    second_batch = select_trimming_batch(
        ranked,
        policy=policy,
        batch_number=2,
    )

    print("\nTRIMMING METRICS")
    print("=" * 60)

    pprint(calculate_trimming_metrics(evaluated))

    print("\nBATCH METRICS")
    print("=" * 60)

    pprint(
        calculate_batch_metrics(
            evaluated,
            ranked,
            batch,
            policy=policy,
        )
    )

    print("\nPROPOSED FIRST BATCH")
    print("=" * 60)

    columns = [
        "candidate_rank",
        "username",
        "following_since",
        "requires_reciprocal_verification",
        "trim_reason",
    ]

    print(batch[columns].to_string(index=False))

    # Validate batch integrity.

    assert len(batch) <= policy.max_batch_size

    assert batch["user_id"].is_unique

    assert batch["is_following"].eq(1).all()

    assert batch[
        "in_latest_following_snapshot"
    ].eq(1).all()

    assert batch["observed_engagements"].isna().all()

    assert set(batch["user_id"]).isdisjoint(
        set(second_batch["user_id"])
    )

    # Validate chronological ranking.

    dates = pd.to_datetime(
        batch["following_since"],
        utc=True,
        errors="coerce",
    )

    assert dates.notna().all()

    assert dates.is_monotonic_increasing

    print("\nVALIDATION: PASS")
    print("No Instagram relationships modified.")


if __name__ == "__main__":
    main()
