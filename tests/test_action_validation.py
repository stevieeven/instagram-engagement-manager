from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from src import action_validation

from src.classification_policy import (
    DEFAULT_POLICY,
)

from src.action_validation import (
    validate_candidate,
    validate_snapshot_freshness,
    validate_action,
)


REFERENCE_TIME = datetime(
    2026, 12, 10, 12, 0,
    tzinfo=timezone.utc,
)


def make_account(**overrides):

    account = {
        "user_id": "100",
        "username": "test_account",
        "is_follower": 1,
        "is_mutual": 0,
        "is_whitelisted": 0,
        "identity_status": "MATCHED",
        "in_latest_snapshot": 1,
        "curation_status": "REVIEW_CANDIDATE",
        "review_decision": "REMOVE_CANDIDATE",
    }

    account.update(overrides)

    return pd.Series(account)


def make_snapshot(age_hours=1, **overrides):

    snapshot = {
        "snapshot_id": 1,
        "status": "PARTIAL",
        "completed_at": (
                REFERENCE_TIME
                - timedelta(hours=age_hours)
        ).isoformat(),
    }

    snapshot.update(overrides)

    return snapshot


def test_eligible_candidate():

    result = validate_candidate(make_account())

    assert result.eligible
    assert result.reasons == ()


@pytest.mark.parametrize(
    "overrides, expected_reason",
    [
        (
                {"review_decision": "KEEP"},
                "No explicit removal decision",
        ),
        (
                {"identity_status": "UNMATCHED"},
                "Account identity unresolved",
        ),
        (
                {"user_id": None},
                "Account identity unresolved",
        ),
        (
                {"user_id": ""},
                "Account identity unresolved",
        ),
        (
                {"is_follower": 0},
                "Account is not a recorded follower",
        ),
        (
                {"in_latest_snapshot": 0},
                "Not observed in latest follower snapshot",
        ),
        (
                {"is_whitelisted": 1},
                "Account is whitelisted",
        ),
        (
                {"is_whitelisted": None},
                "Whitelist status unknown",
        ),
        (
                {"is_mutual": 1},
                "Mutual connection is protected",
        ),
        (
                {"is_mutual": None},
                "Mutual relationship status unknown",
        ),
        (
                {"curation_status": "ENGAGED"},
                "Current classification does not permit action",
        ),
        (
                {"curation_status": "PROTECTED"},
                "Current classification does not permit action",
        ),
    ],
)
def test_blocking_reasons(overrides, expected_reason):

    result = validate_candidate(
        make_account(**overrides)
    )

    assert not result.eligible
    assert expected_reason in result.reasons


def test_multiple_blocking_reasons():

    result = validate_candidate(
        make_account(
            is_whitelisted=1,
            is_mutual=1,
            in_latest_snapshot=0,
        )
    )

    assert not result.eligible
    assert len(result.reasons) == 3


@pytest.mark.parametrize("age_hours", [0, 1, 24])
def test_fresh_snapshot(age_hours):

    result = validate_snapshot_freshness(
        make_snapshot(age_hours),
        reference_time=REFERENCE_TIME,
    )

    assert result.eligible


def test_stale_snapshot():

    result = validate_snapshot_freshness(
        make_snapshot(25),
        reference_time=REFERENCE_TIME,
    )

    assert not result.eligible
    assert "older than 24 hours" in result.reasons[0]


def test_missing_snapshot():

    result = validate_snapshot_freshness(
        None,
        reference_time=REFERENCE_TIME,
    )

    assert not result.eligible


def test_invalid_snapshot_timestamp():

    result = validate_snapshot_freshness(
        make_snapshot(completed_at="invalid"),
        reference_time=REFERENCE_TIME,
    )

    assert not result.eligible


def test_future_snapshot():

    result = validate_snapshot_freshness(
        make_snapshot(-1),
        reference_time=REFERENCE_TIME,
    )

    assert not result.eligible


def test_failed_snapshot():

    result = validate_snapshot_freshness(
        make_snapshot(status="FAILED"),
        reference_time=REFERENCE_TIME,
    )

    assert not result.eligible


@pytest.mark.parametrize(
    "max_age_hours",
    [0, -1, True, 1.5],
)
def test_invalid_freshness_threshold(max_age_hours):

    with pytest.raises(ValueError):

        validate_snapshot_freshness(
            make_snapshot(),
            reference_time=REFERENCE_TIME,
            max_age_hours=max_age_hours,
        )


@pytest.fixture
def fresh_local_data(monkeypatch):

    snapshot = {
        "snapshot_id": 1,
        "status": "PARTIAL",
        "completed_at": (
                datetime.now(timezone.utc)
                - timedelta(hours=1)
        ).isoformat(),
    }

    audience = pd.DataFrame([
        make_account().to_dict()
    ])

    monkeypatch.setattr(
        action_validation,
        "load_latest_snapshot",
        lambda: snapshot,
    )

    monkeypatch.setattr(
        action_validation,
        "load_audience",
        lambda lookback_days: audience.copy(),
    )

    monkeypatch.setattr(
        action_validation,
        "classify_audience",
        lambda df, **kwargs: df,
    )

    return audience


def test_pre_action_validation(fresh_local_data):

    result = validate_action(
        "100",
        DEFAULT_POLICY,
    )

    assert result.eligible


def test_pre_action_detects_new_whitelist(fresh_local_data):

    fresh_local_data.loc[
        0, "is_whitelisted"
    ] = 1

    result = validate_action(
        "100",
        DEFAULT_POLICY,
    )

    assert not result.eligible
    assert "Account is whitelisted" in result.reasons


def test_pre_action_missing_account(fresh_local_data):

    result = validate_action(
        "999",
        DEFAULT_POLICY,
    )

    assert not result.eligible


def test_pre_action_changed_snapshot(
        fresh_local_data,
        monkeypatch,
):

    snapshots = iter([
        {
            "snapshot_id": 1,
            "status": "PARTIAL",
            "completed_at": (
                    datetime.now(timezone.utc)
                    - timedelta(hours=1)
            ).isoformat(),
        },
        {
            "snapshot_id": 2,
            "status": "PARTIAL",
            "completed_at": (
                datetime.now(timezone.utc)
            ).isoformat(),
        },
    ])

    monkeypatch.setattr(
        action_validation,
        "load_latest_snapshot",
        lambda: next(snapshots),
    )

    result = validate_action(
        "100",
        DEFAULT_POLICY,
    )

    assert not result.eligible

    assert (
            "Follower snapshot changed during validation"
            in result.reasons
    )