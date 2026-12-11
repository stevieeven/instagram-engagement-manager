
"""Tests for following trimming, ranking and batching."""

from datetime import datetime, timezone, timedelta

import pandas as pd
import pytest

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
    FollowingRelationshipFilter,
    FollowingSortOrder,
)

from src.trimming_engine import (
    TrimStatus,
    evaluate_trimming_audience,
    get_trim_candidates,
)

from src.trimming_batch import (
    rank_trim_candidates,
    select_trimming_batch,
    calculate_batch_metrics,
)


REFERENCE_TIME = datetime(
    2026, 12, 11, 12, 0,
    tzinfo=timezone.utc,
)


def make_policy(**kwargs):
    return TrimmingPolicy(
        operation=TrimOperation.UNFOLLOW_ACCOUNTS,
        **kwargs,
    )


def make_account(**overrides):
    account = {
        "user_id": "100",
        "username": "account_a",
        "identity_status": "MATCHED",
        "is_follower": None,
        "is_following": 1,
        "is_mutual": None,
        "in_latest_follower_snapshot": 0,
        "in_latest_following_snapshot": 1,
        "follower_membership_status": "UNKNOWN",
        "following_membership_status": "OBSERVED",
        "is_following_whitelisted": 0,
        "following_since": "2018-01-01T00:00:00+00:00",
    }

    account.update(overrides)

    return account


def evaluate_account(policy=None, **overrides):

    audience = pd.DataFrame([
        make_account(**overrides)
    ])

    evaluated = evaluate_trimming_audience(
        audience,
        policy=policy or make_policy(),
        reference_time=REFERENCE_TIME,
    )

    return evaluated.iloc[0]


# --------------------------------------------------
# POLICY TESTS
# --------------------------------------------------


def test_following_policy_defaults():

    policy = make_policy()

    assert policy.minimum_following_age_days == 365

    assert policy.following_sort_order == (
        FollowingSortOrder.OLDEST_FIRST
    )

    assert policy.following_relationship_filter == (
        FollowingRelationshipFilter.FOLLOWING_ONLY_OBSERVED
    )

    assert policy.max_batch_size == 25
    assert policy.protect_mutual_connections
    assert policy.protect_whitelisted_accounts
    assert not policy.uses_engagement


@pytest.mark.parametrize("age", [-1, True, 1.5, "365"])
def test_invalid_following_age(age):

    with pytest.raises((ValueError, TypeError)):
        make_policy(
            minimum_following_age_days=age
        )


def test_invalid_following_sort_order():

    with pytest.raises((ValueError, TypeError)):
        make_policy(
            following_sort_order="INVALID"
        )


def test_invalid_relationship_filter():

    with pytest.raises((ValueError, TypeError)):
        make_policy(
            following_relationship_filter="INVALID"
        )


def test_following_age_cutoff():

    policy = make_policy(
        minimum_following_age_days=365
    )

    assert policy.following_age_cutoff(
        REFERENCE_TIME
    ) == REFERENCE_TIME - timedelta(days=365)


# --------------------------------------------------
# CANDIDATE EVALUATION TESTS
# --------------------------------------------------


def test_old_following_account_is_candidate():

    result = evaluate_account()

    assert result["trim_status"] == TrimStatus.CANDIDATE.value


def test_unknown_reciprocal_membership_requires_verification():

    result = evaluate_account()

    assert result["requires_reciprocal_verification"]


def test_confirmed_non_mutual_candidate():

    result = evaluate_account(
        is_follower=0,
        is_mutual=0,
        follower_membership_status="CONFIRMED_ABSENT",
    )

    assert result["trim_status"] == TrimStatus.CANDIDATE.value

    assert not result["requires_reciprocal_verification"]


def test_following_engagement_not_applicable():

    result = evaluate_account()

    assert pd.isna(result["observed_engagements"])


def test_recent_following_account_retained():

    result = evaluate_account(
        following_since="2026-10-01T00:00:00+00:00"
    )

    assert result["trim_status"] == TrimStatus.RETAINED.value


def test_exact_age_boundary_is_candidate():

    cutoff = REFERENCE_TIME - timedelta(days=365)

    result = evaluate_account(
        following_since=cutoff.isoformat()
    )

    assert result["trim_status"] == TrimStatus.CANDIDATE.value


@pytest.mark.parametrize(
    "relationship_date",
    [
        None,
        "invalid-date",
        "2030-01-01T00:00:00+00:00",
    ],
)
def test_invalid_following_date(relationship_date):

    result = evaluate_account(
        following_since=relationship_date
    )

    assert result["trim_status"] == TrimStatus.UNKNOWN.value


def test_zero_age_disables_date_requirement():

    result = evaluate_account(
        policy=make_policy(
            minimum_following_age_days=0
        ),
        following_since=None,
    )

    assert result["trim_status"] == TrimStatus.CANDIDATE.value


def test_whitelisted_following_protected():

    result = evaluate_account(
        is_following_whitelisted=1
    )

    assert result["trim_status"] == TrimStatus.PROTECTED.value


def test_missing_whitelist_status_unknown():

    result = evaluate_account(
        is_following_whitelisted=None
    )

    assert result["trim_status"] == TrimStatus.UNKNOWN.value


def test_whitelist_protection_disabled_in_preview():

    result = evaluate_account(
        policy=make_policy(
            protect_whitelisted_accounts=False
        ),
        is_following_whitelisted=1,
    )

    assert result["trim_status"] == TrimStatus.CANDIDATE.value


def test_observed_mutual_protected():

    result = evaluate_account(
        is_follower=1,
        is_mutual=1,
        in_latest_follower_snapshot=1,
        follower_membership_status="OBSERVED",
    )

    assert result["trim_status"] == TrimStatus.PROTECTED.value


def test_historical_mutual_protected():

    result = evaluate_account(
        is_follower=1,
        is_mutual=1,
        follower_membership_status="UNVERIFIED",
    )

    assert result["trim_status"] == TrimStatus.PROTECTED.value


def test_unresolved_identity_unknown():

    result = evaluate_account(
        user_id=None,
        identity_status="UNMATCHED",
    )

    assert result["trim_status"] == TrimStatus.UNKNOWN.value


def test_unverified_following_membership_unknown():

    result = evaluate_account(
        in_latest_following_snapshot=0,
        following_membership_status="UNVERIFIED",
    )

    assert result["trim_status"] == TrimStatus.UNKNOWN.value


def test_following_only_filter_excludes_observed_mutual():

    result = evaluate_account(
        policy=make_policy(
            protect_mutual_connections=False
        ),
        is_follower=1,
        is_mutual=1,
        in_latest_follower_snapshot=1,
        follower_membership_status="OBSERVED",
    )

    assert result["trim_status"] == TrimStatus.RETAINED.value


def test_all_observed_filter_with_mutual_protection_disabled():

    result = evaluate_account(
        policy=make_policy(
            protect_mutual_connections=False,
            following_relationship_filter=(
                FollowingRelationshipFilter.ALL_OBSERVED
            ),
        ),
        is_follower=1,
        is_mutual=1,
        in_latest_follower_snapshot=1,
        follower_membership_status="OBSERVED",
    )

    assert result["trim_status"] == TrimStatus.CANDIDATE.value


def test_confirmed_non_mutual_filter_requires_evidence():

    result = evaluate_account(
        policy=make_policy(
            following_relationship_filter=(
                FollowingRelationshipFilter.CONFIRMED_NON_MUTUAL
            )
        )
    )

    assert result["trim_status"] == TrimStatus.UNKNOWN.value


def test_confirmed_non_mutual_filter_accepts_confirmed_absence():

    result = evaluate_account(
        policy=make_policy(
            following_relationship_filter=(
                FollowingRelationshipFilter.CONFIRMED_NON_MUTUAL
            )
        ),
        is_follower=0,
        is_mutual=0,
        follower_membership_status="CONFIRMED_ABSENT",
    )

    assert result["trim_status"] == TrimStatus.CANDIDATE.value


def test_following_population_selection():

    audience = pd.DataFrame([
        make_account(user_id="100"),
        make_account(user_id="200", is_following=0),
        make_account(user_id="300", is_following=None),
    ])

    evaluated = evaluate_trimming_audience(
        audience,
        policy=make_policy(),
        reference_time=REFERENCE_TIME,
    )

    assert evaluated["user_id"].tolist() == ["100"]


def test_evaluation_does_not_modify_input():

    audience = pd.DataFrame([
        make_account()
    ])

    original = audience.copy(deep=True)

    evaluate_trimming_audience(
        audience,
        policy=make_policy(),
        reference_time=REFERENCE_TIME,
    )

    pd.testing.assert_frame_equal(
        audience,
        original,
    )


# --------------------------------------------------
# RANKING AND BATCH TESTS
# --------------------------------------------------


@pytest.fixture
def evaluated_following():

    audience = pd.DataFrame([
        make_account(
            user_id="100",
            username="Zulu",
            following_since="2015-01-01",
        ),
        make_account(
            user_id="200",
            username="alpha",
            following_since="2012-01-01",
        ),
        make_account(
            user_id="300",
            username="Bravo",
            following_since="2020-01-01",
        ),
        make_account(
            user_id="400",
            username="Delta",
            following_since="2012-01-01",
        ),
        make_account(
            user_id="500",
            username="Protected",
            is_following_whitelisted=1,
        ),
    ])

    return evaluate_trimming_audience(
        audience,
        policy=make_policy(),
        reference_time=REFERENCE_TIME,
    )


def test_following_oldest_first(evaluated_following):

    ranked = rank_trim_candidates(
        evaluated_following,
        policy=make_policy(),
    )

    assert ranked["user_id"].tolist() == [
        "200", "400", "100", "300"
    ]


def test_following_newest_first(evaluated_following):

    ranked = rank_trim_candidates(
        evaluated_following,
        policy=make_policy(
            following_sort_order=(
                FollowingSortOrder.NEWEST_FIRST
            )
        ),
    )

    assert ranked["user_id"].tolist() == [
        "300", "100", "200", "400"
    ]


def test_following_alphabetical(evaluated_following):

    ranked = rank_trim_candidates(
        evaluated_following,
        policy=make_policy(
            following_sort_order=(
                FollowingSortOrder.ALPHABETICAL
            )
        ),
    )

    assert ranked["user_id"].tolist() == [
        "200", "300", "400", "100"
    ]


@pytest.mark.parametrize(
    "sort_order",
    [
        FollowingSortOrder.OLDEST_FIRST,
        FollowingSortOrder.NEWEST_FIRST,
    ],
)
def test_missing_dates_ranked_last(
        evaluated_following,
        sort_order,
):

    evaluated = evaluated_following.copy()

    evaluated.loc[
        evaluated["user_id"].eq("100"),
        "following_since",
    ] = None

    ranked = rank_trim_candidates(
        evaluated,
        policy=make_policy(
            following_sort_order=sort_order
        ),
    )

    assert ranked.iloc[-1]["user_id"] == "100"


def test_following_candidate_ranks(evaluated_following):

    ranked = rank_trim_candidates(
        evaluated_following,
        policy=make_policy(),
    )

    assert ranked["candidate_rank"].tolist() == [
        1, 2, 3, 4
    ]


def test_following_batch_exclusions(evaluated_following):

    policy = make_policy(max_batch_size=2)

    ranked = rank_trim_candidates(
        evaluated_following,
        policy=policy,
    )

    batch = select_trimming_batch(
        ranked,
        policy=policy,
        excluded_user_ids=["200"],
    )

    assert batch["user_id"].tolist() == [
        "400", "100"
    ]


def test_following_batches_do_not_overlap(evaluated_following):

    policy = make_policy(max_batch_size=2)

    ranked = rank_trim_candidates(
        evaluated_following,
        policy=policy,
    )

    first = select_trimming_batch(
        ranked,
        policy=policy,
        batch_number=1,
    )

    second = select_trimming_batch(
        ranked,
        policy=policy,
        batch_number=2,
    )

    assert len(first) == 2
    assert len(second) == 2

    assert set(first["user_id"]).isdisjoint(
        set(second["user_id"])
    )


def test_following_batch_metrics(evaluated_following):

    policy = make_policy(max_batch_size=2)

    ranked = rank_trim_candidates(
        evaluated_following,
        policy=policy,
    )

    batch = select_trimming_batch(
        ranked,
        policy=policy,
    )

    metrics = calculate_batch_metrics(
        evaluated_following,
        ranked,
        batch,
        policy=policy,
    )

    assert metrics == {
        "total_evaluated": 5,
        "total_candidates": 4,
        "proposed_batch_size": 2,
        "remaining_candidates_outside_batch": 2,
        "projected_remaining_accounts": 3,
        "projected_remaining_following": 3,
        "projected_reduction_pct": 40.0,
        "batch_requiring_verification": 2,
    }


def test_following_empty_candidate_population():

    audience = pd.DataFrame([
        make_account(
            is_following_whitelisted=1
        )
    ])

    policy = make_policy()

    evaluated = evaluate_trimming_audience(
        audience,
        policy=policy,
        reference_time=REFERENCE_TIME,
    )

    assert get_trim_candidates(evaluated).empty

    ranked = rank_trim_candidates(
        evaluated,
        policy=policy,
    )

    batch = select_trimming_batch(
        ranked,
        policy=policy,
    )

    assert ranked.empty
    assert batch.empty

    metrics = calculate_batch_metrics(
        evaluated,
        ranked,
        batch,
        policy=policy,
    )

    assert metrics["proposed_batch_size"] == 0
    assert metrics["projected_remaining_following"] == 1
    assert metrics["projected_reduction_pct"] == 0.0
