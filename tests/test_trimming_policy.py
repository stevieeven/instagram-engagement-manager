
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone

import pytest

from src.trimming_policy import (
    TrimOperation,
    EngagementType,
    TrimmingPolicy,
    DEFAULT_TRIMMING_POLICY,
    DEFAULT_ENGAGEMENT_TYPES,
    normalize_reference_time,
)


def test_default_policy():

    policy = DEFAULT_TRIMMING_POLICY

    assert policy.operation == (
        TrimOperation.REMOVE_FOLLOWERS
    )

    assert policy.lookback_days == 90
    assert policy.max_observed_engagements == 0
    assert policy.new_connection_grace_days == 14
    assert policy.max_batch_size == 25

    assert policy.protect_mutual_connections
    assert policy.protect_whitelisted_accounts

    assert policy.engagement_types == (
        DEFAULT_ENGAGEMENT_TYPES
    )


def test_custom_policy():

    policy = TrimmingPolicy(
        lookback_days=60,
        max_observed_engagements=2,
        new_connection_grace_days=30,
        max_batch_size=50,
    )

    assert policy.lookback_days == 60
    assert policy.max_observed_engagements == 2
    assert policy.new_connection_grace_days == 30
    assert policy.max_batch_size == 50


def test_policy_is_immutable():

    policy = TrimmingPolicy()

    with pytest.raises(FrozenInstanceError):
        policy.lookback_days = 30


def test_default_policy_is_unchanged():

    TrimmingPolicy(lookback_days=30)

    assert DEFAULT_TRIMMING_POLICY.lookback_days == 90


@pytest.mark.parametrize(
    "field,value",
    [
        ("lookback_days", 0),
        ("lookback_days", -1),
        ("lookback_days", True),
        ("lookback_days", 90.5),
        ("lookback_days", "90"),
        ("max_observed_engagements", -1),
        ("max_observed_engagements", False),
        ("max_observed_engagements", 1.5),
        ("new_connection_grace_days", -1),
        ("new_connection_grace_days", True),
        ("max_batch_size", 0),
        ("max_batch_size", -1),
        ("max_batch_size", True),
        ("max_batch_size", "25"),
    ],
)
def test_invalid_integer_parameters(field, value):

    with pytest.raises(ValueError):
        TrimmingPolicy(**{field: value})


@pytest.mark.parametrize(
    "field,value",
    [
        ("protect_mutual_connections", 1),
        ("protect_mutual_connections", "true"),
        ("protect_whitelisted_accounts", 0),
        ("protect_whitelisted_accounts", None),
    ],
)
def test_invalid_boolean_parameters(field, value):

    with pytest.raises(TypeError):
        TrimmingPolicy(**{field: value})


def test_zero_grace_period():

    policy = TrimmingPolicy(
        new_connection_grace_days=0
    )

    assert policy.new_connection_grace_days == 0


def test_minimum_valid_batch_size():

    policy = TrimmingPolicy(max_batch_size=1)

    assert policy.max_batch_size == 1


def test_invalid_operation():

    with pytest.raises(ValueError):
        TrimmingPolicy(operation="INVALID")


def test_follower_operation_uses_engagement():

    assert TrimmingPolicy().uses_engagement


def test_following_operation_ignores_engagement():

    policy = TrimmingPolicy(
        operation=TrimOperation.UNFOLLOW_ACCOUNTS
    )

    assert not policy.uses_engagement


def test_custom_engagement_types():

    policy = TrimmingPolicy(
        engagement_types=(
            EngagementType.POST_COMMENT,
        )
    )

    assert policy.engagement_types == (
        EngagementType.POST_COMMENT,
    )


def test_empty_engagement_types():

    with pytest.raises(ValueError):
        TrimmingPolicy(engagement_types=())


def test_invalid_engagement_type():

    with pytest.raises(ValueError):
        TrimmingPolicy(
            engagement_types=("unsupported",)
        )


def test_duplicate_engagement_types():

    with pytest.raises(ValueError):
        TrimmingPolicy(
            engagement_types=(
                EngagementType.POST_LIKE,
                EngagementType.POST_LIKE,
            )
        )


def test_engagement_types_must_be_tuple():

    with pytest.raises(TypeError):
        TrimmingPolicy(
            engagement_types=[
                EngagementType.POST_LIKE
            ]
        )


def test_configurable_protection_preferences():

    policy = TrimmingPolicy(
        protect_mutual_connections=False,
        protect_whitelisted_accounts=False,
    )

    assert not policy.protect_mutual_connections
    assert not policy.protect_whitelisted_accounts


@pytest.fixture
def reference_time():

    return datetime(
        2026, 12, 11, 12, 0,
        tzinfo=timezone.utc,
    )


def test_engagement_cutoff(reference_time):

    policy = TrimmingPolicy()

    assert policy.engagement_cutoff(
        reference_time
    ) == reference_time - timedelta(days=90)


def test_connection_grace_cutoff(reference_time):

    policy = TrimmingPolicy()

    assert policy.connection_grace_cutoff(
        reference_time
    ) == reference_time - timedelta(days=14)


def test_zero_grace_cutoff(reference_time):

    policy = TrimmingPolicy(
        new_connection_grace_days=0
    )

    assert policy.connection_grace_cutoff(
        reference_time
    ) == reference_time


def test_normalize_reference_time():

    local_time = datetime(
        2026, 12, 11, 6, 0,
        tzinfo=timezone(timedelta(hours=-6)),
    )

    expected = datetime(
        2026, 12, 11, 12, 0,
        tzinfo=timezone.utc,
    )

    assert normalize_reference_time(
        local_time
    ) == expected


def test_naive_reference_time_rejected():

    with pytest.raises(ValueError):
        normalize_reference_time(
            datetime(2026, 12, 11)
        )


def test_invalid_reference_time_type():

    with pytest.raises(TypeError):
        normalize_reference_time("2026-12-11")


def test_default_reference_time_is_utc():

    result = normalize_reference_time()

    assert result.utcoffset() == timedelta(0)
