from datetime import datetime, timezone
from enum import Enum

import pandas as pd

from src.classification_policy import (
    ClassificationPolicy,
    DEFAULT_POLICY,
)


class CurationStatus(str, Enum):

    ENGAGED = "ENGAGED"
    REVIEW_CANDIDATE = "REVIEW_CANDIDATE"
    PROTECTED = "PROTECTED"
    UNKNOWN = "UNKNOWN"


def classify_follower(
        row: pd.Series,
        policy: ClassificationPolicy,
        reference_time: datetime,
) -> tuple[str, str]:

    # Explicit whitelist protection
    if (
            policy.protect_whitelisted_accounts
            and row["is_whitelisted"] == 1
    ):
        return (
            CurationStatus.PROTECTED.value,
            "Whitelisted account",
        )

    # Mutual relationship protection
    if (
            policy.protect_mutual_relationships
            and row["is_mutual"] == 1
    ):
        return (
            CurationStatus.PROTECTED.value,
            "Mutual connection",
        )

    # Identity verification
    if (
            row["identity_status"] != "MATCHED"
            or pd.isna(row["user_id"])
    ):
        return (
            CurationStatus.UNKNOWN.value,
            "Identity unresolved",
        )

    # Recent follower membership verification
    if row["in_latest_snapshot"] != 1:
        return (
            CurationStatus.UNKNOWN.value,
            "Not verified in latest snapshot",
        )

    if pd.isna(row["is_mutual"]):
        return (
            CurationStatus.UNKNOWN.value,
            "Mutual relationship status unknown",
        )

    # New follower protection
    if policy.new_follower_grace_days > 0:

        follower_since = pd.to_datetime(
            row["follower_since"],
            utc=True,
            errors="coerce",
        )

        if (
                pd.isna(follower_since)
                or follower_since > reference_time
        ):
            return (
                CurationStatus.UNKNOWN.value,
                "Follower date unavailable or invalid",
            )

        if follower_since >= policy.new_follower_cutoff(
                reference_time
        ):
            return (
                CurationStatus.PROTECTED.value,
                "New follower grace period",
            )

    # Observed engagement
    evidence = row["engagement_evidence_status"]

    if evidence == "ENGAGEMENT_OBSERVED":
        return (
            CurationStatus.ENGAGED.value,
            "Engagement observed",
        )

    # Potential review candidate
    if evidence == "NO_ENGAGEMENT_OBSERVED":
        return (
            CurationStatus.REVIEW_CANDIDATE.value,
            "No engagement observed in selected period",
        )

    return (
        CurationStatus.UNKNOWN.value,
        "Insufficient engagement evidence",
    )


def classify_audience(
        df: pd.DataFrame,
        policy: ClassificationPolicy = DEFAULT_POLICY,
        reference_time: datetime | None = None,
) -> pd.DataFrame:

    if reference_time is None:
        reference_time = datetime.now(timezone.utc)

    reference_time = policy.normalize_reference_time(
        reference_time
    )

    followers = df[df["is_follower"] == 1].copy()

    results = [
        classify_follower(
            row,
            policy,
            reference_time,
        )
        for _, row in followers.iterrows()
    ]

    followers["curation_status"] = [
        status for status, _ in results
    ]

    followers["curation_reason"] = [
        reason for _, reason in results
    ]

    return followers


def calculate_curation_metrics(
        df: pd.DataFrame,
) -> dict:

    counts = df["curation_status"].value_counts()

    return {
        "total_followers": len(df),
        "engaged": int(
            counts.get(CurationStatus.ENGAGED.value, 0)
        ),
        "review_candidates": int(
            counts.get(
                CurationStatus.REVIEW_CANDIDATE.value, 0
            )
        ),
        "protected": int(
            counts.get(CurationStatus.PROTECTED.value, 0)
        ),
        "unknown": int(
            counts.get(CurationStatus.UNKNOWN.value, 0)
        ),
    }