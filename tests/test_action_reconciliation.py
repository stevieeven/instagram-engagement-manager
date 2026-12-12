
"""Regression tests for relationship action reconciliation."""

import pandas as pd
import pytest

from pandas.testing import assert_frame_equal

from src.action_reconciliation import (
    reconcile_audience,
    get_membership_evidence_timestamp,
)


USER_ID = "1481131"

SNAPSHOT_TIME = "2026-12-09T15:00:00+00:00"
ACTION_TIME = "2026-12-12T12:00:00+00:00"
NEWER_TIME = "2026-12-13T12:00:00+00:00"


@pytest.fixture
def audience():

    return pd.DataFrame([
        {
            "user_id": USER_ID,
            "username": "test_account",
            "identity_status": "MATCHED",
            "is_follower": 1.0,
            "is_following": float("nan"),
            "is_mutual": float("nan"),
            "follower_membership_status": "OBSERVED",
            "following_membership_status": "UNKNOWN",
            "follower_observed_at": SNAPSHOT_TIME,
            "following_observed_at": None,
            "in_latest_follower_snapshot": 1,
            "in_latest_following_snapshot": 0,
            "follower_snapshot_complete": 0,
            "following_snapshot_complete": 0,
            "follower_snapshot_completed_at": SNAPSHOT_TIME,
            "following_snapshot_completed_at": SNAPSHOT_TIME,
        }
    ])


def evidence(
        action_id=1,
        user_id=USER_ID,
        verified_at=ACTION_TIME,
        verified_follower=0,
        verified_following=0,
):

    return pd.DataFrame([
        {
            "action_id": action_id,
            "user_id": user_id,
            "verified_at": verified_at,
            "verified_follower": verified_follower,
            "verified_following": verified_following,
        }
    ])


# --------------------------------------------------
# BASIC RECONCILIATION
# --------------------------------------------------


def test_empty_evidence_preserves_membership(audience):

    result = reconcile_audience(
        audience,
        pd.DataFrame(),
    )

    assert_frame_equal(
        audience,
        result[audience.columns],
    )

    assert not result.iloc[0]["follower_action_reconciled"]
    assert not result.iloc[0]["following_action_reconciled"]


def test_verified_removal(audience):

    result = reconcile_audience(
        audience,
        evidence(),
    )

    row = result.iloc[0]

    assert row["is_follower"] == 0

    assert (
            row["follower_membership_status"]
            == "CONFIRMED_ABSENT"
    )

    assert row["follower_action_reconciled"]


def test_verified_unfollow(audience):

    audience.loc[0, "is_following"] = 1
    audience.loc[0, "following_membership_status"] = "OBSERVED"
    audience.loc[0, "following_observed_at"] = SNAPSHOT_TIME
    audience.loc[0, "in_latest_following_snapshot"] = 1

    result = reconcile_audience(
        audience,
        evidence(
            verified_follower=1,
            verified_following=0,
        ),
    )

    row = result.iloc[0]

    assert row["is_follower"] == 1
    assert row["is_following"] == 0
    assert row["is_mutual"] == 0

    assert (
            row["following_membership_status"]
            == "CONFIRMED_ABSENT"
    )


def test_both_relationships_absent(audience):

    row = reconcile_audience(
        audience,
        evidence(),
    ).iloc[0]

    assert row["is_follower"] == 0
    assert row["is_following"] == 0
    assert row["is_mutual"] == 0


def test_verified_positive_membership(audience):

    row = reconcile_audience(
        audience,
        evidence(
            verified_follower=1,
            verified_following=1,
        ),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert row["is_following"] == 1
    assert row["is_mutual"] == 1


def test_reconciliation_provenance(audience):

    row = reconcile_audience(
        audience,
        evidence(action_id=42),
    ).iloc[0]

    assert row["follower_action_id"] == 42
    assert row["following_action_id"] == 42

    assert row["follower_action_verified_at"] == ACTION_TIME
    assert row["following_action_verified_at"] == ACTION_TIME


# --------------------------------------------------
# TEMPORAL PRECEDENCE
# --------------------------------------------------


def test_newer_snapshot_supersedes_action(audience):

    audience.loc[0, "follower_observed_at"] = NEWER_TIME

    row = reconcile_audience(
        audience,
        evidence(),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert not row["follower_action_reconciled"]


def test_equal_timestamp_preserves_snapshot(audience):

    audience.loc[0, "follower_observed_at"] = ACTION_TIME

    row = reconcile_audience(
        audience,
        evidence(),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert not row["follower_action_reconciled"]


def test_newer_action_supersedes_snapshot(audience):

    row = reconcile_audience(
        audience,
        evidence(),
    ).iloc[0]

    assert row["is_follower"] == 0
    assert row["follower_action_reconciled"]


def test_older_action_does_not_override_snapshot(audience):

    row = reconcile_audience(
        audience,
        evidence(
            verified_at="2026-12-01T12:00:00+00:00",
        ),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert not row["follower_action_reconciled"]


def test_latest_action_wins(audience):

    observations = pd.concat([
        evidence(
            action_id=1,
            verified_follower=0,
        ),
        evidence(
            action_id=2,
            verified_at=NEWER_TIME,
            verified_follower=1,
        ),
    ], ignore_index=True)

    row = reconcile_audience(
        audience,
        observations,
    ).iloc[0]

    assert row["is_follower"] == 1
    assert row["follower_action_id"] == 2


def test_action_order_does_not_matter(audience):

    observations = pd.concat([
        evidence(
            action_id=2,
            verified_at=NEWER_TIME,
            verified_follower=1,
        ),
        evidence(
            action_id=1,
            verified_follower=0,
        ),
    ], ignore_index=True)

    row = reconcile_audience(
        audience,
        observations,
    ).iloc[0]

    assert row["is_follower"] == 1
    assert row["follower_action_id"] == 2


def test_equal_action_timestamps_use_action_id(audience):

    observations = pd.concat([
        evidence(
            action_id=2,
            verified_follower=1,
        ),
        evidence(
            action_id=1,
            verified_follower=0,
        ),
    ], ignore_index=True)

    row = reconcile_audience(
        audience,
        observations,
    ).iloc[0]

    assert row["is_follower"] == 1
    assert row["follower_action_id"] == 2


# --------------------------------------------------
# COMPLETE AND PARTIAL SNAPSHOTS
# --------------------------------------------------


def test_newer_complete_snapshot_absence_wins(audience):

    audience.loc[0, "is_follower"] = 0

    audience.loc[
        0, "follower_membership_status"
    ] = "CONFIRMED_ABSENT"

    audience.loc[0, "follower_snapshot_complete"] = 1

    audience.loc[
        0, "follower_snapshot_completed_at"
    ] = NEWER_TIME

    audience.loc[0, "follower_observed_at"] = None
    audience.loc[0, "in_latest_follower_snapshot"] = 0

    row = reconcile_audience(
        audience,
        evidence(verified_follower=1),
    ).iloc[0]

    assert row["is_follower"] == 0
    assert not row["follower_action_reconciled"]


def test_newer_action_overrides_complete_snapshot(audience):

    audience.loc[0, "is_follower"] = 0

    audience.loc[
        0, "follower_membership_status"
    ] = "CONFIRMED_ABSENT"

    audience.loc[0, "follower_snapshot_complete"] = 1
    audience.loc[0, "follower_observed_at"] = None
    audience.loc[0, "in_latest_follower_snapshot"] = 0

    row = reconcile_audience(
        audience,
        evidence(verified_follower=1),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert row["follower_action_reconciled"]


def test_partial_snapshot_does_not_override_evidence(audience):

    audience.loc[0, "follower_observed_at"] = None
    audience.loc[0, "in_latest_follower_snapshot"] = 0
    audience.loc[0, "follower_snapshot_complete"] = 0

    audience.loc[
        0, "follower_membership_status"
    ] = "UNVERIFIED"

    audience.loc[
        0, "follower_snapshot_completed_at"
    ] = NEWER_TIME

    row = reconcile_audience(
        audience,
        evidence(),
    ).iloc[0]

    assert row["is_follower"] == 0
    assert row["follower_action_reconciled"]


def test_snapshot_timestamp_helper(audience):

    timestamp = get_membership_evidence_timestamp(
        audience.iloc[0],
        "follower",
    )

    assert timestamp == pd.Timestamp(SNAPSHOT_TIME)


def test_invalid_snapshot_direction(audience):

    with pytest.raises(ValueError):

        get_membership_evidence_timestamp(
            audience.iloc[0],
            "invalid",
        )


# --------------------------------------------------
# IDENTITY AND EVIDENCE VALIDATION
# --------------------------------------------------


@pytest.mark.parametrize(
    "identity_status",
    ["UNMATCHED", "AMBIGUOUS", "NOT_PROCESSED"],
)
def test_unresolved_identity_not_modified(
        audience,
        identity_status,
):

    audience.loc[0, "identity_status"] = identity_status

    row = reconcile_audience(
        audience,
        evidence(),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert not row["follower_action_reconciled"]


def test_unrelated_account_not_modified(audience):

    row = reconcile_audience(
        audience,
        evidence(user_id="999999"),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert not row["follower_action_reconciled"]


@pytest.mark.parametrize(
    "timestamp",
    [None, "", "invalid"],
)
def test_invalid_action_timestamp_ignored(
        audience,
        timestamp,
):

    row = reconcile_audience(
        audience,
        evidence(verified_at=timestamp),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert not row["follower_action_reconciled"]


@pytest.mark.parametrize(
    "membership",
    [None, -1, 2, "invalid"],
)
def test_invalid_membership_evidence_ignored(
        audience,
        membership,
):

    row = reconcile_audience(
        audience,
        evidence(
            verified_follower=membership,
        ),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert not row["follower_action_reconciled"]


def test_directional_evidence_is_independent(audience):

    row = reconcile_audience(
        audience,
        evidence(
            verified_follower=None,
            verified_following=0,
        ),
    ).iloc[0]

    assert row["is_follower"] == 1
    assert row["is_following"] == 0

    assert not row["follower_action_reconciled"]
    assert row["following_action_reconciled"]


# --------------------------------------------------
# HISTORICAL DATA PRESERVATION
# --------------------------------------------------


def test_input_dataframe_not_modified(audience):

    original = audience.copy(deep=True)

    reconcile_audience(
        audience,
        evidence(),
    )

    assert_frame_equal(audience, original)


def test_snapshot_indicators_preserved(audience):

    result = reconcile_audience(
        audience,
        evidence(),
    )

    for column in (
            "in_latest_follower_snapshot",
            "in_latest_following_snapshot",
            "follower_snapshot_complete",
            "following_snapshot_complete",
            "follower_observed_at",
            "following_observed_at",
    ):

        pd.testing.assert_series_equal(
            audience[column],
            result[column],
        )


def test_population_cardinality_preserved(audience):

    result = reconcile_audience(
        audience,
        evidence(),
    )

    assert len(result) == len(audience)


def test_reconciliation_is_idempotent(audience):

    observations = evidence()

    first = reconcile_audience(
        audience,
        observations,
    )

    second = reconcile_audience(
        first,
        observations,
    )

    assert_frame_equal(first, second)


def test_reconciled_follower_count_decreases(audience):

    result = reconcile_audience(
        audience,
        evidence(),
    )

    assert audience["is_follower"].eq(1).sum() == 1
    assert result["is_follower"].eq(1).sum() == 0
