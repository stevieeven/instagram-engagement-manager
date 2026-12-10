
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from src import unfollow_validation as validation

from src.unfollow_validation import (
    validate_unfollow_candidate,
    validate_unfollow_snapshot_freshness,
    validate_unfollow_action,
)


@pytest.fixture
def candidate():

    return pd.Series({
        "user_id": "100",
        "username": "example_account",
        "identity_status": "MATCHED",
        "following_review_decision": "UNFOLLOW_CANDIDATE",
        "is_following": 1,
        "is_follower": 0,
        "in_latest_following_snapshot": 1,
        "in_latest_follower_snapshot": 0,
        "following_membership_status": "OBSERVED",
        "follower_membership_status": "CONFIRMED_ABSENT",
        "is_following_whitelisted": 0,
        "is_follower_whitelisted": 0,
        "is_mutual": 0,
    })


@pytest.fixture
def reference_time():

    return datetime(
        2026, 12, 10, 12, 0,
        tzinfo=timezone.utc,
    )


def make_snapshot(reference_time, age_hours=1):

    return {
        "snapshot_id": 1,
        "status": "PARTIAL",
        "completed_at": (
                reference_time - timedelta(hours=age_hours)
        ).isoformat(),
    }


def test_eligible_candidate(candidate):

    result = validate_unfollow_candidate(candidate)

    assert result.eligible
    assert result.reasons == ()


@pytest.mark.parametrize(
    "field,value",
    [
        ("following_review_decision", "PENDING"),
        ("following_review_decision", "KEEP"),
        ("following_review_decision", "DEFERRED"),
        ("following_review_decision", "REMOVE_CANDIDATE"),
        ("identity_status", "UNMATCHED"),
        ("identity_status", pd.NA),
        ("user_id", None),
        ("user_id", ""),
        ("is_following", 0),
        ("is_following", None),
        ("in_latest_following_snapshot", 0),
        ("following_membership_status", "UNVERIFIED"),
        ("is_following_whitelisted", 1),
        ("is_following_whitelisted", None),
        ("is_mutual", 1),
        ("is_mutual", None),
        ("in_latest_follower_snapshot", 1),
        ("follower_membership_status", "OBSERVED"),
        ("follower_membership_status", "UNKNOWN"),
        ("follower_membership_status", "UNVERIFIED"),
        ("is_follower", None),
    ],
)
def test_blocking_conditions(candidate, field, value):

    candidate[field] = value

    result = validate_unfollow_candidate(candidate)

    assert not result.eligible
    assert result.reasons


def test_multiple_blocking_reasons(candidate):

    candidate["is_following_whitelisted"] = 1
    candidate["following_review_decision"] = "KEEP"

    result = validate_unfollow_candidate(candidate)

    assert not result.eligible
    assert len(result.reasons) == 2


def test_follower_whitelist_is_independent(candidate):

    candidate["is_follower_whitelisted"] = 1

    assert validate_unfollow_candidate(candidate).eligible


def test_engagement_is_not_required(candidate):

    candidate["total_engagements"] = 500

    assert validate_unfollow_candidate(candidate).eligible


@pytest.mark.parametrize(
    "direction",
    ["followers", "following"],
)
def test_fresh_snapshot(reference_time, direction):

    result = validate_unfollow_snapshot_freshness(
        make_snapshot(reference_time),
        relationship=direction,
        reference_time=reference_time,
    )

    assert result.eligible


@pytest.mark.parametrize(
    "direction",
    ["followers", "following"],
)
def test_stale_snapshot(reference_time, direction):

    result = validate_unfollow_snapshot_freshness(
        make_snapshot(reference_time, age_hours=25),
        relationship=direction,
        reference_time=reference_time,
    )

    assert not result.eligible
    assert "24 hours" in result.reasons[0]


def test_exact_freshness_boundary(reference_time):

    result = validate_unfollow_snapshot_freshness(
        make_snapshot(reference_time, age_hours=24),
        relationship="following",
        reference_time=reference_time,
    )

    assert result.eligible


def test_missing_snapshot(reference_time):

    result = validate_unfollow_snapshot_freshness(
        None,
        relationship="following",
        reference_time=reference_time,
    )

    assert not result.eligible


def test_future_snapshot(reference_time):

    result = validate_unfollow_snapshot_freshness(
        make_snapshot(reference_time, age_hours=-1),
        relationship="following",
        reference_time=reference_time,
    )

    assert not result.eligible


def test_invalid_relationship(reference_time):

    with pytest.raises(ValueError):

        validate_unfollow_snapshot_freshness(
            make_snapshot(reference_time),
            relationship="invalid",
            reference_time=reference_time,
        )


def test_invalid_account_id():

    assert not validate_unfollow_action("").eligible


@pytest.fixture
def live_data(monkeypatch, candidate):

    snapshot = make_snapshot(
        datetime.now(timezone.utc)
    )

    audience = pd.DataFrame([candidate.to_dict()])

    monkeypatch.setattr(
        validation,
        "load_latest_snapshot",
        lambda direction: snapshot.copy(),
    )

    monkeypatch.setattr(
        validation,
        "load_unified_audience",
        lambda: audience.copy(),
    )

    return snapshot, audience


def test_validate_action(live_data):

    assert validate_unfollow_action("100").eligible


def test_missing_account(live_data):

    assert not validate_unfollow_action("999").eligible


def test_duplicate_account(monkeypatch, live_data):

    _, audience = live_data

    monkeypatch.setattr(
        validation,
        "load_unified_audience",
        lambda: pd.concat([audience, audience]),
    )

    assert not validate_unfollow_action("100").eligible


def test_updated_whitelist(live_data):

    _, audience = live_data

    audience.loc[0, "is_following_whitelisted"] = 1

    assert not validate_unfollow_action("100").eligible


@pytest.mark.parametrize(
    "stale_direction",
    ["followers", "following"],
)
def test_either_snapshot_can_block(
        monkeypatch,
        live_data,
        stale_direction,
):

    snapshot, _ = live_data

    stale = make_snapshot(
        datetime.now(timezone.utc),
        age_hours=25,
    )

    monkeypatch.setattr(
        validation,
        "load_latest_snapshot",
        lambda direction: (
            stale.copy()
            if direction == stale_direction
            else snapshot.copy()
        ),
    )

    assert not validate_unfollow_action("100").eligible


@pytest.mark.parametrize(
    "changed_direction",
    ["followers", "following"],
)
def test_snapshot_changed_during_validation(
        monkeypatch,
        live_data,
        changed_direction,
):

    snapshot, _ = live_data

    calls = {"followers": 0, "following": 0}

    def load_snapshot(direction):

        calls[direction] += 1

        result = snapshot.copy()

        if (
                direction == changed_direction
                and calls[direction] > 1
        ):
            result["snapshot_id"] = 2

        return result

    monkeypatch.setattr(
        validation,
        "load_latest_snapshot",
        load_snapshot,
    )

    result = validate_unfollow_action("100")

    assert not result.eligible
    assert any(
        "changed during validation" in reason
        for reason in result.reasons
    )
