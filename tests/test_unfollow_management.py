
import pandas as pd
import pytest

from src.unfollow_management import (
    get_unfollow_candidates,
    get_eligible_unfollow_candidates,
    build_unfollow_queue,
    calculate_unfollow_metrics,
)


@pytest.fixture
def audience():

    base = {
        "identity_status": "MATCHED",
        "following_review_decision": "UNFOLLOW_CANDIDATE",
        "is_following": 1,
        "is_follower": 0,
        "in_latest_following_snapshot": 1,
        "in_latest_follower_snapshot": 0,
        "following_membership_status": "OBSERVED",
        "follower_membership_status": "CONFIRMED_ABSENT",
        "is_following_whitelisted": 0,
        "is_mutual": 0,
    }

    return pd.DataFrame([
        {
            **base,
            "user_id": "100",
            "username": "eligible_account",
        },
        {
            **base,
            "user_id": "200",
            "username": "protected_account",
            "is_following_whitelisted": 1,
        },
        {
            **base,
            "user_id": "300",
            "username": "mutual_account",
            "is_mutual": 1,
            "is_follower": 1,
            "in_latest_follower_snapshot": 1,
            "follower_membership_status": "OBSERVED",
        },
        {
            **base,
            "user_id": "400",
            "username": "pending_account",
            "following_review_decision": "PENDING",
        },
        {
            **base,
            "user_id": "500",
            "username": "unknown_account",
            "is_mutual": None,
            "is_follower": None,
            "follower_membership_status": "UNKNOWN",
        },
        {
            **base,
            "user_id": "600",
            "username": "historical_account",
            "in_latest_following_snapshot": 0,
            "following_membership_status": "UNVERIFIED",
        },
    ])


def test_candidate_selection(audience):

    candidates = get_unfollow_candidates(audience)

    assert set(candidates["user_id"]) == {
        "100", "200", "300", "500", "600"
    }


def test_eligible_candidates(audience):

    candidates = get_unfollow_candidates(audience)

    eligible = get_eligible_unfollow_candidates(candidates)

    assert eligible["user_id"].tolist() == ["100"]


def test_metrics(audience):

    assert calculate_unfollow_metrics(audience) == {
        "unfollow_candidates": 5,
        "eligible_candidates": 1,
        "blocked_candidates": 4,
    }


def test_queue_eligibility(audience):

    queue = build_unfollow_queue(audience)

    statuses = dict(
        zip(queue["user_id"], queue["action_eligibility"])
    )

    assert statuses["100"] == "Eligible"

    for user_id in ("200", "300", "500", "600"):
        assert statuses[user_id] == "Blocked"


def test_blocking_reasons(audience):

    queue = build_unfollow_queue(audience)

    reasons = dict(
        zip(queue["user_id"], queue["blocking_reasons"])
    )

    assert reasons["100"] == "None"
    assert "whitelisted" in reasons["200"]
    assert "Mutual connection" in reasons["300"]
    assert "verification" in reasons["500"]
    assert "latest following snapshot" in reasons["600"]


def test_historical_candidate_retained(audience):

    queue = build_unfollow_queue(audience)

    assert "600" in queue["user_id"].tolist()


def test_empty_audience(audience):

    empty = audience.iloc[0:0]

    assert build_unfollow_queue(empty).empty

    assert calculate_unfollow_metrics(empty) == {
        "unfollow_candidates": 0,
        "eligible_candidates": 0,
        "blocked_candidates": 0,
    }


def test_no_candidates(audience):

    audience["following_review_decision"] = "KEEP"

    assert build_unfollow_queue(audience).empty


def test_queue_sorted_by_username(audience):

    queue = build_unfollow_queue(audience)

    usernames = queue["username"].tolist()

    assert usernames == sorted(
        usernames,
        key=str.lower,
    )


def test_source_not_mutated(audience):

    original = audience.copy(deep=True)

    build_unfollow_queue(audience)

    pd.testing.assert_frame_equal(
        audience,
        original,
    )
