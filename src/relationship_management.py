import pandas as pd

from src.review import ReviewDecision
from src.action_validation import validate_candidate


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
    Retrieve candidates satisfying the
    current local eligibility requirements.
    """

    mask = pd.Series(
        [
            validate_candidate(row).eligible
            for _, row in candidates.iterrows()
        ],
        index=candidates.index,
        dtype=bool,
    )

    return candidates.loc[mask].copy()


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