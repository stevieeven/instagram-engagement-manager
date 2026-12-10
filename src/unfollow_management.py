
import pandas as pd

from src.following_review import FollowingReviewDecision

from src.unfollow_validation import (
    validate_unfollow_candidate,
)


def get_unfollow_candidates(
        audience: pd.DataFrame,
) -> pd.DataFrame:
    """
    Retrieve accounts explicitly marked for unfollowing.

    Preserve blocked candidates so their review
    decisions and blocking reasons remain visible.
    """

    return audience.loc[
        audience["following_review_decision"].eq(
            FollowingReviewDecision.UNFOLLOW_CANDIDATE.value
        )
    ].copy()


def get_eligible_unfollow_candidates(
        candidates: pd.DataFrame,
) -> pd.DataFrame:
    """
    Retrieve candidates satisfying local business rules.

    Snapshot freshness is evaluated separately.
    """

    mask = pd.Series(
        [
            validate_unfollow_candidate(row).eligible
            for _, row in candidates.iterrows()
        ],
        index=candidates.index,
        dtype=bool,
    )

    return candidates.loc[mask].copy()


def build_unfollow_queue(
        audience: pd.DataFrame,
) -> pd.DataFrame:
    """
    Enrich unfollow candidates with local eligibility
    and explicit blocking reasons.
    """

    candidates = get_unfollow_candidates(audience)

    results = [
        validate_unfollow_candidate(row)
        for _, row in candidates.iterrows()
    ]

    candidates["action_eligibility"] = [
        "Eligible" if result.eligible else "Blocked"
        for result in results
    ]

    candidates["blocking_reasons"] = [
        "; ".join(result.reasons) or "None"
        for result in results
    ]

    return candidates.sort_values(
        "username",
        key=lambda series: series.str.lower(),
    )


def calculate_unfollow_metrics(
        audience: pd.DataFrame,
) -> dict:
    """
    Calculate unfollow candidate queue metrics.
    """

    queue = build_unfollow_queue(audience)

    eligible = int(
        queue["action_eligibility"].eq("Eligible").sum()
    )

    return {
        "unfollow_candidates": len(queue),
        "eligible_candidates": eligible,
        "blocked_candidates": len(queue) - eligible,
    }
