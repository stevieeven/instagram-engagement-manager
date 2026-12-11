
"""Ranking and batch selection for trimming previews."""

from collections.abc import Iterable

import pandas as pd

from src.trimming_engine import get_trim_candidates

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
    FollowingSortOrder,
    DEFAULT_TRIMMING_POLICY,
)


def rank_trim_candidates(
        evaluated: pd.DataFrame,
        policy: TrimmingPolicy = DEFAULT_TRIMMING_POLICY,
) -> pd.DataFrame:
    """
    Rank candidates according to the trimming operation.

    Follower trimming:
        1. Lowest observed engagement.
        2. Oldest follower relationship.
        3. Stable user identifier.

    Following trimming:
        1. Selected following sort order.
        2. Stable user identifier.

    Missing relationship dates are ranked last.
    """

    candidates = get_trim_candidates(evaluated)

    if candidates["user_id"].isna().any():
        raise ValueError(
            "Candidates must have stable user IDs"
        )

    candidates["user_id"] = (
        candidates["user_id"].astype(str).str.strip()
    )

    if candidates["user_id"].eq("").any():
        raise ValueError(
            "Candidate user IDs cannot be empty"
        )

    if candidates["user_id"].duplicated().any():
        raise ValueError(
            "Duplicate candidate user IDs"
        )

    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:

        candidates = rank_follower_candidates(
            candidates
        )

    elif policy.operation == TrimOperation.UNFOLLOW_ACCOUNTS:

        candidates = rank_following_candidates(
            candidates,
            policy,
        )

    else:
        raise ValueError(
            "Unsupported trimming operation"
        )

    candidates = candidates.reset_index(drop=True)

    candidates["candidate_rank"] = range(
        1, len(candidates) + 1
    )

    return candidates


def rank_follower_candidates(
        candidates: pd.DataFrame,
) -> pd.DataFrame:
    """
    Rank follower candidates by engagement,
    relationship age and stable identity.
    """

    candidates = candidates.copy()

    candidates["_relationship_date"] = pd.to_datetime(
        candidates["follower_since"],
        utc=True,
        errors="coerce",
    )

    candidates = candidates.sort_values(
        by=[
            "observed_engagements",
            "_relationship_date",
            "user_id",
        ],
        ascending=[True, True, True],
        na_position="last",
    )

    return candidates.drop(
        columns=["_relationship_date"]
    )


def rank_following_candidates(
        candidates: pd.DataFrame,
        policy: TrimmingPolicy,
) -> pd.DataFrame:
    """
    Rank following candidates using the selected
    following sort order.

    Engagement counts are not used.
    """

    candidates = candidates.copy()

    sort_order = policy.following_sort_order

    if sort_order == FollowingSortOrder.ALPHABETICAL:

        candidates["_normalized_username"] = (
            candidates["username"]
            .astype("string")
            .str.casefold()
        )

        candidates = candidates.sort_values(
            by=[
                "_normalized_username",
                "user_id",
            ],
            ascending=[True, True],
            na_position="last",
        )

        return candidates.drop(
            columns=["_normalized_username"]
        )

    if sort_order not in (
            FollowingSortOrder.OLDEST_FIRST,
            FollowingSortOrder.NEWEST_FIRST,
    ):
        raise ValueError(
            "Unsupported following sort order"
        )

    candidates["_relationship_date"] = pd.to_datetime(
        candidates["following_since"],
        utc=True,
        errors="coerce",
    )

    oldest_first = (
            sort_order == FollowingSortOrder.OLDEST_FIRST
    )

    candidates = candidates.sort_values(
        by=[
            "_relationship_date",
            "user_id",
        ],
        ascending=[
            oldest_first,
            True,
        ],
        na_position="last",
    )

    return candidates.drop(
        columns=["_relationship_date"]
    )


def exclude_candidates(
        ranked: pd.DataFrame,
        excluded_user_ids: Iterable[str] = (),
) -> pd.DataFrame:
    """
    Exclude selected accounts from a proposed batch.

    Exclusions do not change persisted account data.
    """

    if isinstance(excluded_user_ids, str):
        raise TypeError(
            "excluded_user_ids must be a collection"
        )

    excluded = {
        str(user_id).strip()
        for user_id in excluded_user_ids
    }

    return ranked.loc[
        ~ranked["user_id"].isin(excluded)
    ].copy()


def select_trimming_batch(
        ranked: pd.DataFrame,
        policy: TrimmingPolicy = DEFAULT_TRIMMING_POLICY,
        excluded_user_ids: Iterable[str] = (),
        batch_number: int = 1,
) -> pd.DataFrame:
    """
    Select a proposed batch from ranked candidates.

    Batch numbering starts at one.
    No relationship actions are performed.
    """

    if (
            isinstance(batch_number, bool)
            or not isinstance(batch_number, int)
            or batch_number < 1
    ):
        raise ValueError(
            "batch_number must be a positive integer"
        )

    available = exclude_candidates(
        ranked,
        excluded_user_ids,
    )

    available = available.sort_values(
        "candidate_rank"
    )

    start = (
            (batch_number - 1)
            * policy.max_batch_size
    )

    end = start + policy.max_batch_size

    return available.iloc[start:end].copy()


def calculate_batch_metrics(
        evaluated: pd.DataFrame,
        ranked: pd.DataFrame,
        batch: pd.DataFrame,
        policy: TrimmingPolicy = DEFAULT_TRIMMING_POLICY,
) -> dict:
    """
    Calculate projected directional audience changes.

    Projections are hypothetical, not confirmed
    relationship changes.
    """

    total = len(evaluated)
    candidate_count = len(ranked)
    batch_count = len(batch)

    candidate_ids = set(ranked["user_id"])
    batch_ids = set(batch["user_id"])

    if batch["user_id"].duplicated().any():
        raise ValueError(
            "Duplicate accounts in proposed batch"
        )

    if not batch_ids.issubset(candidate_ids):
        raise ValueError(
            "Batch contains non-candidate accounts"
        )

    if candidate_count > total:
        raise ValueError(
            "Candidate count exceeds audience size"
        )

    verification_count = int(
        batch[
            "requires_reciprocal_verification"
        ].sum()
    )

    projected_remaining = total - batch_count

    metrics = {
        "total_evaluated": total,

        "total_candidates": candidate_count,

        "proposed_batch_size": batch_count,

        "remaining_candidates_outside_batch": (
                candidate_count - batch_count
        ),

        "projected_remaining_accounts": (
            projected_remaining
        ),

        "projected_reduction_pct": (
            round(batch_count / total * 100, 2)
            if total else 0.0
        ),

        "batch_requiring_verification": (
            verification_count
        ),
    }

    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:

        metrics["projected_remaining_followers"] = (
            projected_remaining
        )

    elif policy.operation == TrimOperation.UNFOLLOW_ACCOUNTS:

        metrics["projected_remaining_following"] = (
            projected_remaining
        )

    else:
        raise ValueError(
            "Unsupported trimming operation"
        )

    return metrics
