
from datetime import datetime, timezone

import pandas as pd

from src.action_validation import (
    ValidationResult,
    validate_snapshot_freshness,
    MAX_SNAPSHOT_AGE_HOURS,
)

from src.dashboard_data import (
    load_unified_audience,
    load_latest_snapshot,
)

from src.following_review import FollowingReviewDecision


def matches(value, expected) -> bool:
    """Safely compare nullable scalar values."""

    return bool(pd.notna(value) and value == expected)


def validate_unfollow_candidate(
        account: pd.Series,
) -> ValidationResult:
    """
    Evaluate local unfollow eligibility.

    Review decisions do not authorize execution.
    """

    reasons = []

    if not matches(
            account.get("following_review_decision"),
            FollowingReviewDecision.UNFOLLOW_CANDIDATE.value,
    ):
        reasons.append("No explicit unfollow decision")

    user_id = account.get("user_id")

    if (
            not matches(account.get("identity_status"), "MATCHED")
            or pd.isna(user_id)
            or not str(user_id).strip()
    ):
        reasons.append("Account identity unresolved")

    if not matches(account.get("is_following"), 1):
        reasons.append("Account is not recorded as following")

    if not matches(
            account.get("in_latest_following_snapshot"), 1
    ):
        reasons.append(
            "Not observed in latest following snapshot"
        )

    if not matches(
            account.get("following_membership_status"),
            "OBSERVED",
    ):
        reasons.append("Following membership not verified")

    whitelist = account.get("is_following_whitelisted")

    if pd.isna(whitelist):
        reasons.append("Following whitelist status unknown")

    elif whitelist != 0:
        reasons.append("Account is whitelisted for following")

    mutual = account.get("is_mutual")
    follower_membership = account.get(
        "follower_membership_status"
    )

    if (
            matches(mutual, 1)
            or matches(
        account.get("in_latest_follower_snapshot"), 1
    )
            or matches(follower_membership, "OBSERVED")
    ):
        reasons.append("Mutual connection is protected")

    elif (
            not matches(mutual, 0)
            or not matches(
        follower_membership, "CONFIRMED_ABSENT"
    )
            or not matches(account.get("is_follower"), 0)
    ):
        reasons.append(
            "Reciprocal membership requires verification"
        )

    return ValidationResult(
        eligible=not reasons,
        reasons=tuple(reasons),
    )


def validate_unfollow_snapshot_freshness(
        snapshot: dict | None,
        relationship: str,
        reference_time: datetime | None = None,
        max_age_hours: int = MAX_SNAPSHOT_AGE_HOURS,
) -> ValidationResult:
    """
    Apply the shared freshness policy to either
    relationship direction.
    """

    if relationship not in ("followers", "following"):
        raise ValueError("Unsupported relationship")

    result = validate_snapshot_freshness(
        snapshot,
        reference_time=reference_time,
        max_age_hours=max_age_hours,
    )

    if result.eligible:
        return result

    label = (
        "Follower"
        if relationship == "followers"
        else "Following"
    )

    return ValidationResult(
        eligible=False,
        reasons=tuple(
            f"{label}: "
            + reason.replace(
                "follower snapshot", "snapshot"
            ).replace(
                "Follower snapshot", "Snapshot"
            )
            for reason in result.reasons
        ),
    )


def validate_unfollow_action(
        user_id: str,
        max_age_hours: int = MAX_SNAPSHOT_AGE_HOURS,
) -> ValidationResult:
    """
    Reload current local data and reevaluate eligibility.

    This function does not contact Instagram or
    authorize or execute an unfollow action.
    """

    if not isinstance(user_id, str) or not user_id.strip():
        return ValidationResult(
            eligible=False,
            reasons=("Invalid account identity",),
        )

    reference_time = datetime.now(timezone.utc)

    directions = ("followers", "following")

    snapshots_before = {
        direction: load_latest_snapshot(direction)
        for direction in directions
    }

    reasons = []

    for direction in directions:

        result = validate_unfollow_snapshot_freshness(
            snapshots_before[direction],
            relationship=direction,
            reference_time=reference_time,
            max_age_hours=max_age_hours,
        )

        reasons.extend(result.reasons)

    if reasons:
        return ValidationResult(
            eligible=False,
            reasons=tuple(reasons),
        )

    # Bypass Streamlit caches.
    audience = load_unified_audience()

    for direction in directions:

        snapshot_after = load_latest_snapshot(direction)

        if (
                snapshot_after is None
                or snapshots_before[direction]["snapshot_id"]
                != snapshot_after["snapshot_id"]
        ):
            reasons.append(
                f"{direction.title()} snapshot changed "
                "during validation"
            )

    if reasons:
        return ValidationResult(
            eligible=False,
            reasons=tuple(reasons),
        )

    accounts = audience.loc[
        audience["user_id"].eq(user_id)
    ]

    if len(accounts) != 1:
        return ValidationResult(
            eligible=False,
            reasons=(
                "Account missing or ambiguous "
                "in current audience",
            ),
        )

    return validate_unfollow_candidate(
        accounts.iloc[0]
    )
