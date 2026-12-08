
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone

import pytest

from src.classification_policy import (
    ClassificationPolicy,
    ClassificationStatus,
    DEFAULT_POLICY
)


REFERENCE_TIME = datetime(
    2026, 12, 5, 12, 0, 0,
    tzinfo=timezone.utc
)


def test_default_policy():

    assert DEFAULT_POLICY.lookback_days == 90
    assert DEFAULT_POLICY.new_follower_grace_days == 14

    assert DEFAULT_POLICY.protect_mutual_relationships
    assert DEFAULT_POLICY.protect_whitelisted_accounts

    assert DEFAULT_POLICY.require_manual_review
    assert not DEFAULT_POLICY.allow_automatic_removal


def test_custom_policy():

    policy = ClassificationPolicy(
        lookback_days=60,
        new_follower_grace_days=7,
        protect_mutual_relationships=False
    )

    assert policy.lookback_days == 60
    assert policy.new_follower_grace_days == 7
    assert not policy.protect_mutual_relationships

    # Default policy must remain unchanged.

    assert DEFAULT_POLICY.lookback_days == 90


def test_policy_immutability():

    policy = ClassificationPolicy()

    with pytest.raises(FrozenInstanceError):

        policy.lookback_days = 30


@pytest.mark.parametrize("value", [0, -1, True])
def test_invalid_lookback(value):

    with pytest.raises(ValueError):

        ClassificationPolicy(
            lookback_days=value
        )


def test_invalid_grace_period():

    with pytest.raises(ValueError):

        ClassificationPolicy(
            new_follower_grace_days=-1
        )


def test_automatic_removal_rejected():

    with pytest.raises(ValueError):

        ClassificationPolicy(
            allow_automatic_removal=True
        )


def test_manual_review_required():

    with pytest.raises(ValueError):

        ClassificationPolicy(
            require_manual_review=False
        )


def test_engagement_cutoff():

    cutoff = DEFAULT_POLICY.engagement_cutoff(
        REFERENCE_TIME
    )

    expected = datetime(
        2026, 9, 6, 12, 0, 0,
        tzinfo=timezone.utc
    )

    assert cutoff == expected


def test_new_follower_cutoff():

    cutoff = DEFAULT_POLICY.new_follower_cutoff(
        REFERENCE_TIME
    )

    expected = datetime(
        2026, 11, 21, 12, 0, 0,
        tzinfo=timezone.utc
    )

    assert cutoff == expected


def test_timezone_normalization():

    central_time = timezone(
        timedelta(hours=-6)
    )

    local_reference = datetime(
        2026, 12, 5, 6, 0, 0,
        tzinfo=central_time
    )

    normalized = DEFAULT_POLICY.normalize_reference_time(
        local_reference
    )

    assert normalized == REFERENCE_TIME
    assert normalized.tzinfo == timezone.utc

    assert (
            DEFAULT_POLICY.engagement_cutoff(local_reference)
            == DEFAULT_POLICY.engagement_cutoff(REFERENCE_TIME)
    )


def test_naive_datetime_rejected():

    naive_reference = datetime(
        2026, 12, 5, 12, 0, 0
    )

    with pytest.raises(ValueError):

        DEFAULT_POLICY.engagement_cutoff(
            naive_reference
        )


def test_classification_statuses():

    expected = {
        "ACTIVE_CONFIRMED",
        "ACTIVE_INFERRED",
        "INACTIVE_CANDIDATE",
        "INSUFFICIENT_COVERAGE",
        "IDENTITY_UNRESOLVED",
        "NEW_FOLLOWER",
        "PROTECTED"
    }

    actual = {
        status.value
        for status in ClassificationStatus
    }

    assert actual == expected
