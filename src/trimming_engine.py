
"""Read-only, parameter-driven audience trimming."""

from datetime import datetime
from enum import Enum

import pandas as pd

from src.dashboard_data import load_trimming_audience

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
    EngagementType,
    DEFAULT_TRIMMING_POLICY,
    normalize_reference_time,
)


class TrimStatus(str, Enum):

    CANDIDATE = "CANDIDATE"
    RETAINED = "RETAINED"
    PROTECTED = "PROTECTED"
    UNKNOWN = "UNKNOWN"


ENGAGEMENT_COLUMNS = {
    EngagementType.POST_LIKE: "post_likes",
    EngagementType.POST_COMMENT: "post_comments",
    EngagementType.STORY_LIKE: "story_likes",
}


def matches(value, expected) -> bool:
    """Safely compare nullable scalar values."""

    return bool(
        pd.notna(value) and value == expected
    )


def calculate_observed_engagements(
        row: pd.Series,
        policy: TrimmingPolicy,
) -> int | None:
    """
    Count only the engagement types selected
    by the trimming policy.
    """

    total = 0

    for engagement_type in policy.engagement_types:

        column = ENGAGEMENT_COLUMNS[engagement_type]

        value = row.get(column)

        if pd.isna(value):
            return None

        try:

            count = int(value)

            if count < 0 or count != value:
                return None

        except (ValueError, TypeError, OverflowError):

            return None

        total += count

    return total


def evaluate_follower(
        row: pd.Series,
        policy: TrimmingPolicy,
        reference_time: datetime,
) -> tuple[str, str, int | None, bool]:
    """
    Evaluate a follower against trimming parameters.

    Returns:
        status
        reason
        selected engagement count
        requires reciprocal membership verification
    """

    engagements = calculate_observed_engagements(
        row,
        policy,
    )

    reciprocal_status = row.get(
        "following_membership_status"
    )

    mutual = (
            matches(row.get("is_mutual"), 1)
            or matches(
        row.get("in_latest_following_snapshot"), 1
    )
            or matches(reciprocal_status, "OBSERVED")
    )

    reciprocal_absence_confirmed = (
            matches(reciprocal_status, "CONFIRMED_ABSENT")
            and matches(row.get("is_following"), 0)
            and not mutual
    )

    requires_verification = (
            not mutual
            and not reciprocal_absence_confirmed
    )

    def result(status, reason):

        return (
            status.value,
            reason,
            engagements,
            requires_verification,
        )

    # Explicit directional whitelist protection.

    if policy.protect_whitelisted_accounts:

        whitelist = row.get(
            "is_follower_whitelisted"
        )

        if matches(whitelist, 1):

            return result(
                TrimStatus.PROTECTED,
                "Whitelisted follower",
            )

    # Protect observed or historically known mutuals.

    if policy.protect_mutual_connections and mutual:

        return result(
            TrimStatus.PROTECTED,
            "Mutual connection",
        )

    # Stable identity is required.

    user_id = row.get("user_id")

    if (
            not matches(
                row.get("identity_status"), "MATCHED"
            )
            or pd.isna(user_id)
            or not str(user_id).strip()
    ):

        return result(
            TrimStatus.UNKNOWN,
            "Identity unresolved",
        )

    # Verify positive follower membership evidence.

    if (
            not matches(
                row.get("in_latest_follower_snapshot"), 1
            )
            or not matches(
        row.get("follower_membership_status"),
        "OBSERVED",
    )
    ):

        return result(
            TrimStatus.UNKNOWN,
            "Follower membership not verified",
        )

    if (
            policy.protect_whitelisted_accounts
            and not matches(
        row.get("is_follower_whitelisted"), 0
    )
    ):

        return result(
            TrimStatus.UNKNOWN,
            "Whitelist status unavailable",
        )

    # Apply new follower grace period.

    if policy.new_connection_grace_days > 0:

        follower_since = pd.to_datetime(
            row.get("follower_since"),
            utc=True,
            errors="coerce",
        )

        if (
                pd.isna(follower_since)
                or follower_since > reference_time
        ):

            return result(
                TrimStatus.UNKNOWN,
                "Follower date unavailable or invalid",
            )

        if follower_since >= (
                policy.connection_grace_cutoff(
                    reference_time
                )
        ):

            return result(
                TrimStatus.PROTECTED,
                "New follower grace period",
            )

    # Evaluate selected engagement evidence.

    if engagements is None:

        return result(
            TrimStatus.UNKNOWN,
            "Engagement evidence unavailable",
        )

    if engagements > policy.max_observed_engagements:

        return result(
            TrimStatus.RETAINED,
            "Above selected engagement threshold",
        )

    # Unknown reciprocal membership does not prevent
    # inclusion in a read-only candidate preview.
    # It must be resolved before any relationship action.

    if (
            policy.protect_mutual_connections
            and requires_verification
    ):

        return result(
            TrimStatus.CANDIDATE,
            "Low observed engagement; "
            "reciprocal membership requires verification",
        )

    return result(
        TrimStatus.CANDIDATE,
        "Within selected engagement threshold",
    )


def evaluate_trimming_audience(
        audience: pd.DataFrame,
        policy: TrimmingPolicy = DEFAULT_TRIMMING_POLICY,
        reference_time: datetime | None = None,
) -> pd.DataFrame:
    """
    Evaluate the entire follower population.

    Does not modify the input dataframe, persist
    decisions or perform relationship actions.
    """

    if policy.operation != TrimOperation.REMOVE_FOLLOWERS:

        raise NotImplementedError(
            "Following trimming is not implemented yet"
        )

    reference_time = normalize_reference_time(
        reference_time
    )

    followers = audience.loc[
        audience["is_follower"].eq(1).fillna(False)
    ].copy()

    results = [
        evaluate_follower(
            row,
            policy,
            reference_time,
        )
        for _, row in followers.iterrows()
    ]

    followers["trim_status"] = [
        result[0] for result in results
    ]

    followers["trim_reason"] = [
        result[1] for result in results
    ]

    followers["observed_engagements"] = pd.array(
        [result[2] for result in results],
        dtype="Int64",
    )

    followers["requires_reciprocal_verification"] = [
        result[3] for result in results
    ]

    return followers


def generate_trimming_preview(
        policy: TrimmingPolicy = DEFAULT_TRIMMING_POLICY,
        reference_time: datetime | None = None,
) -> pd.DataFrame:
    """
    Load current local data and generate a preview
    using a consistent evaluation reference time.
    """

    if policy.operation != TrimOperation.REMOVE_FOLLOWERS:

        raise NotImplementedError(
            "Following trimming is not implemented yet"
        )

    reference_time = normalize_reference_time(
        reference_time
    )

    audience = load_trimming_audience(
        lookback_days=policy.lookback_days,
        reference_time=reference_time,
    )

    return evaluate_trimming_audience(
        audience,
        policy=policy,
        reference_time=reference_time,
    )


def get_trim_candidates(
        evaluated: pd.DataFrame,
) -> pd.DataFrame:

    return evaluated.loc[
        evaluated["trim_status"].eq(
            TrimStatus.CANDIDATE.value
        )
    ].copy()


def calculate_trimming_metrics(
        evaluated: pd.DataFrame,
) -> dict:

    counts = evaluated["trim_status"].value_counts()

    candidates = get_trim_candidates(evaluated)

    return {
        "total_evaluated": len(evaluated),

        "candidates": int(
            counts.get(TrimStatus.CANDIDATE.value, 0)
        ),

        "retained": int(
            counts.get(TrimStatus.RETAINED.value, 0)
        ),

        "protected": int(
            counts.get(TrimStatus.PROTECTED.value, 0)
        ),

        "unknown": int(
            counts.get(TrimStatus.UNKNOWN.value, 0)
        ),

        "candidates_requiring_verification": int(
            candidates[
                "requires_reciprocal_verification"
            ].sum()
        ),
    }
