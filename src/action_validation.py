from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pandas as pd

from src.curation import (
    CurationStatus,
    classify_audience,
)

from src.classification_policy import (
    ClassificationPolicy,
)

from src.dashboard_data import (
    load_audience,
    load_latest_snapshot,
)

from src.review import ReviewDecision


MAX_SNAPSHOT_AGE_HOURS = 24


@dataclass(frozen=True)
class ValidationResult:

    eligible: bool
    reasons: tuple[str, ...]


def validate_candidate(
        account: pd.Series,
) -> ValidationResult:
    """
    Evaluate local relationship action eligibility
    and return explicit blocking reasons.
    """

    reasons = []

    if account["review_decision"] != (
            ReviewDecision.REMOVE_CANDIDATE.value
    ):
        reasons.append(
            "No explicit removal decision"
        )

    if (
            account["identity_status"] != "MATCHED"
            or pd.isna(account["user_id"])
            or not str(account["user_id"]).strip()
    ):
        reasons.append(
            "Account identity unresolved"
        )

    if (
            pd.isna(account["is_follower"])
            or account["is_follower"] != 1
    ):
        reasons.append(
            "Account is not a recorded follower"
        )

    if (
            pd.isna(account["in_latest_snapshot"])
            or account["in_latest_snapshot"] != 1
    ):
        reasons.append(
            "Not observed in latest follower snapshot"
        )

    if pd.isna(account["is_whitelisted"]):

        reasons.append(
            "Whitelist status unknown"
        )

    elif account["is_whitelisted"] != 0:

        reasons.append(
            "Account is whitelisted"
        )

    if pd.isna(account["is_mutual"]):

        reasons.append(
            "Mutual relationship status unknown"
        )

    elif account["is_mutual"] != 0:

        reasons.append(
            "Mutual connection is protected"
        )

    if account["curation_status"] != (
            CurationStatus.REVIEW_CANDIDATE.value
    ):
        reasons.append(
            "Current classification does not permit action"
        )

    return ValidationResult(
        eligible=not reasons,
        reasons=tuple(reasons),
    )


def validate_snapshot_freshness(
        snapshot: dict | None,
        reference_time: datetime | None = None,
        max_age_hours: int = MAX_SNAPSHOT_AGE_HOURS,
) -> ValidationResult:
    """
    Determine whether the latest follower
    snapshot is sufficiently recent.
    """

    if (
            isinstance(max_age_hours, bool)
            or not isinstance(max_age_hours, int)
            or max_age_hours <= 0
    ):
        raise ValueError(
            "max_age_hours must be a positive integer"
        )

    if reference_time is None:
        reference_time = datetime.now(timezone.utc)

    if reference_time.utcoffset() is None:
        raise ValueError(
            "reference_time must be timezone-aware"
        )

    if snapshot is None:

        return ValidationResult(
            eligible=False,
            reasons=("No follower snapshot available",),
        )

    if snapshot.get("status") not in (
            "SUCCESS",
            "PARTIAL",
    ):

        return ValidationResult(
            eligible=False,
            reasons=("Snapshot status is invalid",),
        )

    completed_at = pd.to_datetime(
        snapshot.get("completed_at"),
        utc=True,
        errors="coerce",
    )

    if pd.isna(completed_at):

        return ValidationResult(
            eligible=False,
            reasons=("Snapshot timestamp unavailable",),
        )

    age = reference_time - completed_at

    if age < timedelta(0):

        return ValidationResult(
            eligible=False,
            reasons=("Snapshot timestamp is in the future",),
        )

    if age > timedelta(hours=max_age_hours):

        return ValidationResult(
            eligible=False,
            reasons=(
                f"Follower snapshot is older than "
                f"{max_age_hours} hours",
            ),
        )

    return ValidationResult(
        eligible=True,
        reasons=(),
    )


def validate_action(
        user_id: str,
        policy: ClassificationPolicy,
        max_age_hours: int = MAX_SNAPSHOT_AGE_HOURS,
) -> ValidationResult:
    """
    Reload local audience data and reevaluate
    eligibility immediately before confirmation.

    This function does not modify Instagram
    or authorize a relationship action.
    """

    if not isinstance(user_id, str) or not user_id.strip():

        return ValidationResult(
            eligible=False,
            reasons=("Invalid account identity",),
        )

    reference_time = datetime.now(timezone.utc)

    snapshot_before = load_latest_snapshot()

    freshness = validate_snapshot_freshness(
        snapshot_before,
        reference_time=reference_time,
        max_age_hours=max_age_hours,
    )

    if not freshness.eligible:
        return freshness

    # Bypass the Streamlit audience cache.

    audience = load_audience(
        policy.lookback_days
    )

    snapshot_after = load_latest_snapshot()

    if (
            snapshot_after is None
            or snapshot_before["snapshot_id"]
            != snapshot_after["snapshot_id"]
    ):

        return ValidationResult(
            eligible=False,
            reasons=(
                "Follower snapshot changed during validation",
            ),
        )

    classified = classify_audience(
        audience,
        policy=policy,
        reference_time=reference_time,
    )

    matches = classified[
        classified["user_id"] == user_id
        ]

    if len(matches) != 1:

        return ValidationResult(
            eligible=False,
            reasons=(
                "Account missing or ambiguous in current audience",
            ),
        )

    return validate_candidate(
        matches.iloc[0]
    )