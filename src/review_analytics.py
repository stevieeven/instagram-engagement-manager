import pandas as pd

from src.curation import CurationStatus
from src.review import ReviewDecision

def get_review_queue(
        classified: pd.DataFrame,
) -> pd.DataFrame:
    """
    Return followers currently eligible for manual review.
    """

    return classified[
        classified["curation_status"]
        == CurationStatus.REVIEW_CANDIDATE.value
        ].copy()

def calculate_review_metrics(
        classified: pd.DataFrame,
) -> dict:
    """
    Calculate review progress for the current review queue.
    """

    queue = get_review_queue(classified)

    counts = queue["review_decision"].value_counts()

    total = len(queue)

    pending = int(
        counts.get(ReviewDecision.PENDING.value, 0)
    )

    keep = int(
        counts.get(ReviewDecision.KEEP.value, 0)
    )

    remove_candidates = int(
        counts.get(
            ReviewDecision.REMOVE_CANDIDATE.value,
            0,
        )
    )

    deferred = int(
        counts.get(ReviewDecision.DEFERRED.value, 0)
    )

    reviewed = keep + remove_candidates

    return {
        "total_candidates": total,
        "pending": pending,
        "keep": keep,
        "remove_candidates": remove_candidates,
        "deferred": deferred,
        "reviewed": reviewed,
        "progress_pct": (
            round(reviewed / total * 100, 2)
            if total
            else 0.0
        ),
    }