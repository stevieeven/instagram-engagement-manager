from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from src.classification_policy import ClassificationPolicy

from src.curation import (
    CurationStatus,
    classify_audience,
    calculate_curation_metrics,
)


REFERENCE_TIME = datetime(
    2026, 12, 8, 12, 0, tzinfo=timezone.utc
)


def make_follower(**overrides):

    follower = {
        "username": "test_account",
        "user_id": "12345",
        "is_follower": 1,
        "is_following": 0,
        "is_mutual": 0,
        "is_whitelisted": 0,
        "in_latest_snapshot": 1,
        "identity_status": "MATCHED",
        "follower_since": (
                REFERENCE_TIME - timedelta(days=365)
        ).isoformat(),
        "total_engagements": 0,
        "engagement_evidence_status":
            "NO_ENGAGEMENT_OBSERVED",
    }

    follower.update(overrides)

    return follower


def classify_one(policy=None, **overrides):

    df = pd.DataFrame([
        make_follower(**overrides)
    ])

    result = classify_audience(
        df,
        policy=policy or ClassificationPolicy(),
        reference_time=REFERENCE_TIME,
    )

    return result.iloc[0]["curation_status"]


def test_no_engagement_is_review_candidate():

    assert classify_one() == (
        CurationStatus.REVIEW_CANDIDATE.value
    )


def test_observed_engagement_is_engaged():

    assert classify_one(
        total_engagements=3,
        engagement_evidence_status="ENGAGEMENT_OBSERVED",
    ) == CurationStatus.ENGAGED.value


def test_mutual_connection_is_protected():

    assert classify_one(
        is_mutual=1,
        is_following=1,
    ) == CurationStatus.PROTECTED.value


def test_mutual_protection_can_be_disabled():

    policy = ClassificationPolicy(
        protect_mutual_relationships=False
    )

    assert classify_one(
        policy=policy,
        is_mutual=1,
        is_following=1,
    ) == CurationStatus.REVIEW_CANDIDATE.value


def test_whitelisted_account_is_protected():

    assert classify_one(
        is_whitelisted=1,
    ) == CurationStatus.PROTECTED.value


def test_whitelist_protection_can_be_disabled():

    policy = ClassificationPolicy(
        protect_whitelisted_accounts=False
    )

    assert classify_one(
        policy=policy,
        is_whitelisted=1,
    ) == CurationStatus.REVIEW_CANDIDATE.value


def test_unresolved_identity_is_unknown():

    assert classify_one(
        user_id=None,
        identity_status="UNMATCHED",
    ) == CurationStatus.UNKNOWN.value


def test_unverified_membership_is_unknown():

    assert classify_one(
        in_latest_snapshot=0,
    ) == CurationStatus.UNKNOWN.value


def test_new_follower_is_protected():

    follower_since = (
            REFERENCE_TIME - timedelta(days=5)
    ).isoformat()

    assert classify_one(
        follower_since=follower_since,
    ) == CurationStatus.PROTECTED.value


def test_grace_period_boundary_is_protected():

    follower_since = (
            REFERENCE_TIME - timedelta(days=14)
    ).isoformat()

    assert classify_one(
        follower_since=follower_since,
    ) == CurationStatus.PROTECTED.value


def test_grace_period_can_be_disabled():

    policy = ClassificationPolicy(
        new_follower_grace_days=0
    )

    assert classify_one(
        policy=policy,
        follower_since=REFERENCE_TIME.isoformat(),
    ) == CurationStatus.REVIEW_CANDIDATE.value


@pytest.mark.parametrize(
    "follower_since",
    [
        None,
        "invalid-date",
        (
                REFERENCE_TIME + timedelta(days=1)
        ).isoformat(),
    ],
)
def test_invalid_follower_date_is_unknown(
        follower_since,
):

    assert classify_one(
        follower_since=follower_since,
    ) == CurationStatus.UNKNOWN.value


def test_protection_takes_precedence_over_engagement():

    assert classify_one(
        is_mutual=1,
        is_following=1,
        total_engagements=5,
        engagement_evidence_status="ENGAGEMENT_OBSERVED",
    ) == CurationStatus.PROTECTED.value


def test_unknown_engagement_evidence():

    assert classify_one(
        engagement_evidence_status="UNEXPECTED_STATUS",
    ) == CurationStatus.UNKNOWN.value


def test_following_only_accounts_are_excluded():

    df = pd.DataFrame([
        make_follower(
            username="follower",
        ),
        make_follower(
            username="following_only",
            user_id="67890",
            is_follower=0,
            is_following=1,
        ),
    ])

    result = classify_audience(
        df,
        reference_time=REFERENCE_TIME,
    )

    assert len(result) == 1
    assert result.iloc[0]["username"] == "follower"


def test_curation_metrics_reconcile():

    df = pd.DataFrame([
        make_follower(
            username="candidate",
            user_id="1",
        ),
        make_follower(
            username="engaged",
            user_id="2",
            total_engagements=2,
            engagement_evidence_status="ENGAGEMENT_OBSERVED",
        ),
        make_follower(
            username="protected",
            user_id="3",
            is_whitelisted=1,
        ),
        make_follower(
            username="unknown",
            user_id=None,
            identity_status="UNMATCHED",
        ),
    ])

    result = classify_audience(
        df,
        reference_time=REFERENCE_TIME,
    )

    metrics = calculate_curation_metrics(result)

    assert metrics == {
        "total_followers": 4,
        "engaged": 1,
        "review_candidates": 1,
        "protected": 1,
        "unknown": 1,
    }


def test_classification_does_not_modify_input():

    df = pd.DataFrame([
        make_follower()
    ])

    original = df.copy(deep=True)

    classify_audience(
        df,
        reference_time=REFERENCE_TIME,
    )

    pd.testing.assert_frame_equal(df, original)


def test_empty_follower_population():

    df = pd.DataFrame([
        make_follower(is_follower=0)
    ])

    result = classify_audience(
        df,
        reference_time=REFERENCE_TIME,
    )

    metrics = calculate_curation_metrics(result)

    assert metrics == {
        "total_followers": 0,
        "engaged": 0,
        "review_candidates": 0,
        "protected": 0,
        "unknown": 0,
    }