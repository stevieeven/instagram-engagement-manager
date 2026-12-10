import pandas as pd

from src.curation import CurationStatus
from src.review import ReviewDecision


def get_removal_candidates(
        classified: pd.DataFrame,
) -> pd.DataFrame:
    """
    Retrieve followers explicitly marked
    for removal consideration.

    A saved review decision does not
    establish eligibility or authorize action.
    """

    return classified[
        (classified["is_follower"] == 1)
        & (
                classified["review_decision"]
                == ReviewDecision.REMOVE_CANDIDATE.value
        )
        ].copy()


def get_eligible_candidates(
        candidates: pd.DataFrame,
) -> pd.DataFrame:
    """
    Retrieve candidates that satisfy
    the current local eligibility requirements.
    """

    return candidates[
        (candidates["is_follower"] == 1)
        & (
                candidates["review_decision"]
                == ReviewDecision.REMOVE_CANDIDATE.value
        )
        & (
                candidates["curation_status"]
                == CurationStatus.REVIEW_CANDIDATE.value
        )
        & (candidates["identity_status"] == "MATCHED")
        & (candidates["in_latest_snapshot"] == 1)
        & (candidates["is_whitelisted"] == 0)
        & (candidates["is_mutual"] == 0)
        & (candidates["user_id"].notna())
        ].copy()


def calculate_relationship_metrics(
        classified: pd.DataFrame,
) -> dict:
    """
    Calculate relationship management metrics.
    """

    candidates = get_removal_candidates(classified)

    eligible = get_eligible_candidates(candidates)

    return {
        "removal_candidates": len(candidates),
        "eligible_candidates": len(eligible),
        "blocked_candidates": (
                len(candidates) - len(eligible)
        ),
    }