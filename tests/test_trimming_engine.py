
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from src import trimming_engine as engine

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
    EngagementType,
)

from src.trimming_engine import (
    TrimStatus,
    calculate_observed_engagements,
    evaluate_follower,
    evaluate_trimming_audience,
    generate_trimming_preview,
    get_trim_candidates,
    calculate_trimming_metrics,
)


@pytest.fixture
def reference_time():

    return datetime(
        2026, 12, 11, 12, 0,
        tzinfo=timezone.utc,
    )


@pytest.fixture
def follower(reference_time):

    return pd.Series({
        "user_id": "100",
        "username": "example_follower",
        "identity_status": "MATCHED",
        "is_follower": 1,
        "is_following": 0,
        "is_mutual": 0,
        "in_latest_follower_snapshot": 1,
        "in_latest_following_snapshot": 0,
        "follower_membership_status": "OBSERVED",
        "following_membership_status": "CONFIRMED_ABSENT",
        "is_follower_whitelisted": 0,
        "is_following_whitelisted": 0,
        "follower_since": (
                reference_time - timedelta(days=180)
        ).isoformat(),
        "post_likes": 0,
        "post_comments": 0,
        "story_likes": 0,
    })


def test_zero_engagement_candidate(
        follower, reference_time
):

    status, _, count, verification = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.CANDIDATE.value
    assert count == 0
    assert not verification


def test_engaged_follower_retained(
        follower, reference_time
):

    follower["post_likes"] = 1

    status, _, count, _ = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.RETAINED.value
    assert count == 1


def test_threshold_is_inclusive(
        follower, reference_time
):

    follower["post_likes"] = 2

    status, _, count, _ = evaluate_follower(
        follower,
        TrimmingPolicy(max_observed_engagements=2),
        reference_time,
    )

    assert status == TrimStatus.CANDIDATE.value
    assert count == 2


def test_selected_engagement_types(follower):

    follower["post_likes"] = 10
    follower["post_comments"] = 2
    follower["story_likes"] = 3

    policy = TrimmingPolicy(
        engagement_types=(
            EngagementType.POST_COMMENT,
            EngagementType.STORY_LIKE,
        )
    )

    assert calculate_observed_engagements(
        follower, policy
    ) == 5


def test_all_default_engagement_types(follower):

    follower["post_likes"] = 2
    follower["post_comments"] = 3
    follower["story_likes"] = 4

    assert calculate_observed_engagements(
        follower, TrimmingPolicy()
    ) == 9


@pytest.mark.parametrize(
    "value",
    [None, pd.NA, -1, 1.5, "invalid"],
)
def test_invalid_engagement_evidence(
        follower, value, reference_time
):

    follower["post_likes"] = value

    status, _, count, _ = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.UNKNOWN.value
    assert count is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("is_follower_whitelisted", 1),
        ("is_mutual", 1),
        ("in_latest_following_snapshot", 1),
        ("following_membership_status", "OBSERVED"),
    ],
)
def test_protected_accounts(
        follower, field, value, reference_time
):

    follower[field] = value

    status, _, _, _ = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.PROTECTED.value


def test_directional_whitelist_independence(
        follower, reference_time
):

    follower["is_following_whitelisted"] = 1

    status, _, _, _ = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.CANDIDATE.value


def test_disabled_whitelist_preview_protection(
        follower, reference_time
):

    follower["is_follower_whitelisted"] = 1

    status, _, _, _ = evaluate_follower(
        follower,
        TrimmingPolicy(
            protect_whitelisted_accounts=False
        ),
        reference_time,
    )

    assert status == TrimStatus.CANDIDATE.value


def test_disabled_mutual_preview_protection(
        follower, reference_time
):

    follower["is_mutual"] = 1

    status, _, _, _ = evaluate_follower(
        follower,
        TrimmingPolicy(
            protect_mutual_connections=False
        ),
        reference_time,
    )

    assert status == TrimStatus.CANDIDATE.value


@pytest.mark.parametrize(
    "field,value",
    [
        ("identity_status", "UNMATCHED"),
        ("identity_status", pd.NA),
        ("user_id", None),
        ("user_id", ""),
        ("in_latest_follower_snapshot", 0),
        ("follower_membership_status", "UNVERIFIED"),
        ("is_follower_whitelisted", None),
    ],
)
def test_unknown_relationship_evidence(
        follower, field, value, reference_time
):

    follower[field] = value

    status, _, _, _ = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.UNKNOWN.value


@pytest.mark.parametrize(
    "days",
    [0, 7, 14],
)
def test_new_follower_protection(
        follower, days, reference_time
):

    follower["follower_since"] = (
            reference_time - timedelta(days=days)
    ).isoformat()

    status, _, _, _ = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.PROTECTED.value


@pytest.mark.parametrize(
    "value",
    [None, "invalid", "2099-01-01T00:00:00Z"],
)
def test_invalid_follower_date(
        follower, value, reference_time
):

    follower["follower_since"] = value

    status, _, _, _ = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.UNKNOWN.value


def test_zero_grace_period(
        follower, reference_time
):

    follower["follower_since"] = None

    status, _, _, _ = evaluate_follower(
        follower,
        TrimmingPolicy(
            new_connection_grace_days=0
        ),
        reference_time,
    )

    assert status == TrimStatus.CANDIDATE.value


@pytest.mark.parametrize(
    "membership_status",
    ["UNKNOWN", "UNVERIFIED", None],
)
def test_unknown_reciprocal_membership(
        follower, membership_status, reference_time
):

    follower["is_following"] = None
    follower["is_mutual"] = None

    follower["following_membership_status"] = (
        membership_status
    )

    status, reason, _, verification = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.CANDIDATE.value
    assert verification
    assert "verification" in reason


@pytest.fixture
def audience(follower):

    base = follower.to_dict()

    return pd.DataFrame([
        {
            **base,
            "user_id": "100",
        },
        {
            **base,
            "user_id": "200",
            "post_likes": 5,
        },
        {
            **base,
            "user_id": "300",
            "is_mutual": 1,
        },
        {
            **base,
            "user_id": "400",
            "is_follower_whitelisted": 1,
        },
        {
            **base,
            "user_id": "500",
            "is_follower": 0,
        },
        {
            **base,
            "user_id": None,
            "identity_status": "UNMATCHED",
        },
        {
            **base,
            "user_id": "700",
            "is_mutual": None,
            "is_following": None,
            "following_membership_status": "UNKNOWN",
        },
    ])


def test_evaluate_followers_only(
        audience, reference_time
):

    evaluated = evaluate_trimming_audience(
        audience,
        reference_time=reference_time,
    )

    assert len(evaluated) == 6
    assert "500" not in evaluated["user_id"].tolist()


def test_candidate_population(
        audience, reference_time
):

    evaluated = evaluate_trimming_audience(
        audience,
        reference_time=reference_time,
    )

    candidates = get_trim_candidates(evaluated)

    assert set(candidates["user_id"]) == {
        "100", "700"
    }


def test_metrics_reconcile(
        audience, reference_time
):

    evaluated = evaluate_trimming_audience(
        audience,
        reference_time=reference_time,
    )

    metrics = calculate_trimming_metrics(evaluated)

    assert metrics == {
        "total_evaluated": 6,
        "candidates": 2,
        "retained": 1,
        "protected": 2,
        "unknown": 1,
        "candidates_requiring_verification": 1,
    }


def test_batch_limit_not_applied_to_population(
        audience, reference_time
):

    evaluated = evaluate_trimming_audience(
        audience,
        policy=TrimmingPolicy(max_batch_size=1),
        reference_time=reference_time,
    )

    assert len(get_trim_candidates(evaluated)) == 2


def test_input_not_mutated(
        audience, reference_time
):

    original = audience.copy(deep=True)

    evaluate_trimming_audience(
        audience,
        reference_time=reference_time,
    )

    pd.testing.assert_frame_equal(
        audience,
        original,
    )


def test_empty_audience(
        audience, reference_time
):

    evaluated = evaluate_trimming_audience(
        audience.iloc[0:0],
        reference_time=reference_time,
    )

    assert evaluated.empty

    assert calculate_trimming_metrics(evaluated) == {
        "total_evaluated": 0,
        "candidates": 0,
        "retained": 0,
        "protected": 0,
        "unknown": 0,
        "candidates_requiring_verification": 0,
    }


def test_no_individual_review_required(
        follower, reference_time
):

    follower["review_decision"] = "PENDING"

    status, _, _, _ = evaluate_follower(
        follower,
        TrimmingPolicy(),
        reference_time,
    )

    assert status == TrimStatus.CANDIDATE.value


def test_preview_passes_policy_to_loader(
        monkeypatch, audience, reference_time
):

    captured = {}

    def load_audience(
            lookback_days, reference_time
    ):

        captured["lookback_days"] = lookback_days
        captured["reference_time"] = reference_time

        return audience.copy()

    monkeypatch.setattr(
        engine,
        "load_trimming_audience",
        load_audience,
    )

    policy = TrimmingPolicy(lookback_days=60)

    result = generate_trimming_preview(
        policy,
        reference_time=reference_time,
    )

    assert len(result) == 6
    assert captured["lookback_days"] == 60
    assert captured["reference_time"] == reference_time


def test_following_operation_supported(
        audience, reference_time
):
    policy = TrimmingPolicy(
        operation=TrimOperation.UNFOLLOW_ACCOUNTS
    )

    result = evaluate_trimming_audience(
        audience,
        policy=policy,
        reference_time=reference_time,
    )

    expected_count = int(
        audience["is_following"].eq(1).sum()
    )

    assert len(result) == expected_count

    assert result["is_following"].eq(1).all()

    assert result["observed_engagements"].isna().all()

    assert result["trim_status"].isin(
        [
            "CANDIDATE",
            "RETAINED",
            "PROTECTED",
            "UNKNOWN",
        ]
    ).all()