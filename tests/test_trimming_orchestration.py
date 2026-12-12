
"""Tests for single-account trimming execution preflight."""

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

import src.trimming_orchestration as orchestration

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
)

from src.trimming_manifest import (
    create_trimming_manifest,
    calculate_manifest_fingerprint,
)


REFERENCE_TIME = datetime(
    2026, 12, 12, 12, 0, 0,
    tzinfo=timezone.utc,
)

USER_ID = "123456"


@pytest.fixture
def policy():

    return TrimmingPolicy()


@pytest.fixture
def candidate():

    return {
        "user_id": USER_ID,
        "username": "test_account",
        "identity_status": "MATCHED",
        "candidate_rank": 1,
        "trim_status": "CANDIDATE",
        "trim_reason": "Within selected engagement threshold",
        "requires_reciprocal_verification": True,
        "is_follower": 1,
        "is_following": None,
        "is_mutual": None,
        "in_latest_follower_snapshot": 1,
        "in_latest_following_snapshot": 0,
        "follower_membership_status": "OBSERVED",
        "following_membership_status": "UNKNOWN",
        "is_follower_whitelisted": 0,
        "is_following_whitelisted": None,
    }


@pytest.fixture
def snapshot():

    return {
        "snapshot_id": 10,
        "status": "PARTIAL",
        "is_complete": 0,
        "completed_at": (
                REFERENCE_TIME - timedelta(hours=1)
        ).isoformat(),
    }


@pytest.fixture
def manifest(candidate, policy):

    return create_trimming_manifest(
        batch=pd.DataFrame([candidate]),
        selected_user_ids=[USER_ID],
        policy=policy,
        batch_fingerprint="test-batch-fingerprint",
        reference_time=REFERENCE_TIME,
    )


@pytest.fixture(autouse=True)
def mock_data_sources(
        monkeypatch,
        candidate,
        snapshot,
):

    monkeypatch.setattr(
        orchestration,
        "load_latest_snapshot",
        lambda relationship: snapshot.copy(),
    )

    monkeypatch.setattr(
        orchestration,
        "generate_trimming_preview",
        lambda *args, **kwargs: pd.DataFrame(
            [candidate]
        ),
    )


def refresh_fingerprint(manifest):

    payload = {
        key: value
        for key, value in manifest.items()
        if key != "manifest_fingerprint"
    }

    manifest["manifest_fingerprint"] = (
        calculate_manifest_fingerprint(payload)
    )

    return manifest


def prepare(manifest, policy, **overrides):

    arguments = {
        "manifest": manifest,
        "user_id": USER_ID,
        "policy": policy,
        "confirmed_manifest_fingerprint":
            manifest["manifest_fingerprint"],
        "confirmed_user_id": USER_ID,
        "warnings_acknowledged": True,
        "reference_time": REFERENCE_TIME,
    }

    arguments.update(overrides)

    return orchestration.prepare_single_action(
        **arguments
    )


# --------------------------------------------------
# SUCCESSFUL PREFLIGHT
# --------------------------------------------------

def test_valid_preflight(manifest, policy):

    result = prepare(manifest, policy)

    assert result.eligible
    assert result.user_id == USER_ID
    assert not result.blockers
    assert result.warnings


def test_preflight_preserves_manifest_fingerprint(
        manifest,
        policy,
):

    result = prepare(manifest, policy)

    assert (
            result.manifest_fingerprint
            == manifest["manifest_fingerprint"]
    )


def test_manifest_not_modified(manifest, policy):

    original = deepcopy(manifest)

    prepare(manifest, policy)

    assert manifest == original


# --------------------------------------------------
# MANIFEST INTEGRITY
# --------------------------------------------------

def test_tampered_manifest_blocked(manifest, policy):

    manifest["selected_count"] = 999

    result = prepare(manifest, policy)

    assert not result.eligible

    assert (
            "Manifest fingerprint validation failed"
            in result.blockers
    )


@pytest.mark.parametrize(
    "field,value,expected",
    [
        (
                "manifest_version",
                999,
                "Unsupported manifest version",
        ),
        (
                "status",
                "EXECUTE",
                "Invalid manifest status",
        ),
        (
                "execution_authorized",
                True,
                "Manifest cannot independently authorize execution",
        ),
        (
                "operation",
                "UNFOLLOW_ACCOUNTS",
                "Manifest operation mismatch",
        ),
        (
                "selected_count",
                2,
                "Manifest selection count mismatch",
        ),
        (
                "accounts",
                None,
                "Invalid manifest accounts",
        ),
        (
                "accounts",
                ["invalid"],
                "Invalid manifest account record",
        ),
    ],
)
def test_invalid_manifest_fields(
        manifest,
        policy,
        field,
        value,
        expected,
):

    manifest[field] = value

    refresh_fingerprint(manifest)

    result = prepare(manifest, policy)

    assert not result.eligible
    assert expected in result.blockers


def test_policy_mismatch(manifest, policy):

    changed_policy = replace(
        policy,
        lookback_days=180,
    )

    result = prepare(manifest, changed_policy)

    assert not result.eligible
    assert "Manifest policy mismatch" in result.blockers


def test_duplicate_manifest_accounts(manifest, policy):

    manifest["accounts"].append(
        deepcopy(manifest["accounts"][0])
    )

    manifest["selected_count"] = 2

    refresh_fingerprint(manifest)

    result = prepare(manifest, policy)

    assert not result.eligible

    assert (
            "Duplicate manifest account IDs"
            in result.blockers
    )


def test_invalid_manifest_account_id(manifest, policy):

    manifest["accounts"][0]["user_id"] = "invalid"

    refresh_fingerprint(manifest)

    result = prepare(manifest, policy)

    assert not result.eligible

    assert "Invalid manifest account ID" in result.blockers


def test_account_not_in_manifest(manifest, policy):

    result = prepare(
        manifest,
        policy,
        user_id="999999",
        confirmed_user_id="999999",
    )

    assert not result.eligible

    assert (
            "Account is not uniquely selected in manifest"
            in result.blockers
    )


# --------------------------------------------------
# CONFIRMATION
# --------------------------------------------------

def test_manifest_confirmation_mismatch(
        manifest,
        policy,
):

    result = prepare(
        manifest,
        policy,
        confirmed_manifest_fingerprint="incorrect",
    )

    assert not result.eligible

    assert (
            "Manifest confirmation mismatch"
            in result.blockers
    )


def test_account_confirmation_mismatch(
        manifest,
        policy,
):

    result = prepare(
        manifest,
        policy,
        confirmed_user_id="999999",
    )

    assert not result.eligible

    assert (
            "Account confirmation mismatch"
            in result.blockers
    )


def test_warnings_require_acknowledgment(
        manifest,
        policy,
):

    result = prepare(
        manifest,
        policy,
        warnings_acknowledged=False,
    )

    assert not result.eligible

    assert (
            "Execution warnings require acknowledgment"
            in result.blockers
    )


# --------------------------------------------------
# MANIFEST FRESHNESS
# --------------------------------------------------

@pytest.mark.parametrize(
    "timestamp",
    [
        (
                REFERENCE_TIME - timedelta(minutes=31)
        ).isoformat(),
        (
                REFERENCE_TIME + timedelta(minutes=1)
        ).isoformat(),
        "invalid",
        "2026-12-12T12:00:00",
        None,
    ],
)
def test_invalid_manifest_timestamp(
        manifest,
        policy,
        timestamp,
):

    manifest["created_at"] = timestamp

    refresh_fingerprint(manifest)

    result = prepare(manifest, policy)

    assert not result.eligible

    assert (
            "Manifest expired or timestamp invalid"
            in result.blockers
    )


def test_manifest_exact_age_boundary(
        manifest,
        policy,
):

    manifest["created_at"] = (
            REFERENCE_TIME - timedelta(minutes=30)
    ).isoformat()

    refresh_fingerprint(manifest)

    assert prepare(manifest, policy).eligible


# --------------------------------------------------
# SNAPSHOT FRESHNESS
# --------------------------------------------------

def test_missing_snapshot(
        manifest,
        policy,
        monkeypatch,
):

    monkeypatch.setattr(
        orchestration,
        "load_latest_snapshot",
        lambda relationship: None,
    )

    result = prepare(manifest, policy)

    assert not result.eligible
    assert "Target snapshot unavailable" in result.blockers


def test_failed_snapshot(manifest, policy, snapshot):

    snapshot["status"] = "FAILED"

    result = prepare(manifest, policy)

    assert not result.eligible
    assert "Invalid snapshot status" in result.blockers


@pytest.mark.parametrize(
    "timestamp",
    [
        (
                REFERENCE_TIME - timedelta(hours=25)
        ).isoformat(),
        (
                REFERENCE_TIME + timedelta(hours=1)
        ).isoformat(),
        "invalid",
        None,
    ],
)
def test_invalid_snapshot_timestamp(
        manifest,
        policy,
        snapshot,
        timestamp,
):

    snapshot["completed_at"] = timestamp

    result = prepare(manifest, policy)

    assert not result.eligible

    assert (
            "Target snapshot expired or timestamp invalid"
            in result.blockers
    )


def test_snapshot_exact_age_boundary(
        manifest,
        policy,
        snapshot,
):

    snapshot["completed_at"] = (
            REFERENCE_TIME - timedelta(hours=24)
    ).isoformat()

    assert prepare(manifest, policy).eligible


def test_partial_snapshot_is_advisory(
        manifest,
        policy,
):

    result = prepare(manifest, policy)

    assert result.eligible

    assert (
            "Target snapshot coverage is not confirmed complete"
            in result.warnings
    )


def test_snapshot_changes_during_validation(
        manifest,
        policy,
        snapshot,
        monkeypatch,
):

    snapshots = iter([
        snapshot.copy(),
        {
            **snapshot,
            "snapshot_id": 11,
        },
    ])

    monkeypatch.setattr(
        orchestration,
        "load_latest_snapshot",
        lambda relationship: next(snapshots),
    )

    result = prepare(manifest, policy)

    assert not result.eligible

    assert (
            "Target snapshot changed during validation"
            in result.blockers
    )


# --------------------------------------------------
# FRESH ACCOUNT VALIDATION
# --------------------------------------------------

@pytest.mark.parametrize(
    "field,value,expected",
    [
        (
                "is_follower_whitelisted",
                1,
                "Whitelisted account",
        ),
        (
                "is_follower_whitelisted",
                None,
                "Whitelist status unavailable",
        ),
        (
                "identity_status",
                "UNMATCHED",
                "Account identity unresolved",
        ),
        (
                "trim_status",
                "RETAINED",
                "Account is not a trimming candidate",
        ),
        (
                "is_follower",
                0,
                "Target relationship unavailable",
        ),
        (
                "in_latest_follower_snapshot",
                0,
                "Target relationship not observed in latest snapshot",
        ),
        (
                "follower_membership_status",
                "UNVERIFIED",
                "Target membership not verified",
        ),
        (
                "is_mutual",
                1,
                "Protected mutual connection",
        ),
    ],
)
def test_fresh_candidate_protection(
        manifest,
        policy,
        candidate,
        field,
        value,
        expected,
):

    candidate[field] = value

    result = prepare(manifest, policy)

    assert not result.eligible
    assert expected in result.blockers


def test_account_no_longer_present(
        manifest,
        policy,
        monkeypatch,
):

    monkeypatch.setattr(
        orchestration,
        "generate_trimming_preview",
        lambda *args, **kwargs: pd.DataFrame(
            columns=["user_id"]
        ),
    )

    result = prepare(manifest, policy)

    assert not result.eligible

    assert (
            "Account is no longer uniquely eligible"
            in result.blockers
    )


def test_duplicate_audience_identity(
        manifest,
        policy,
        candidate,
        monkeypatch,
):

    monkeypatch.setattr(
        orchestration,
        "generate_trimming_preview",
        lambda *args, **kwargs: pd.DataFrame(
            [candidate, candidate]
        ),
    )

    result = prepare(manifest, policy)

    assert not result.eligible

    assert (
            "Account is no longer uniquely eligible"
            in result.blockers
    )


# --------------------------------------------------
# ADVISORY WARNINGS
# --------------------------------------------------

def test_unknown_reciprocal_membership_is_advisory(
        manifest,
        policy,
):

    result = prepare(manifest, policy)

    assert result.eligible

    assert (
            "Reciprocal membership not confirmed"
            in result.warnings
    )


def test_incomplete_engagement_is_advisory(
        manifest,
        policy,
):

    result = prepare(manifest, policy)

    assert result.eligible

    assert (
            "Historical engagement coverage may be incomplete"
            in result.warnings
    )


# --------------------------------------------------
# FOLLOWING OPERATION
# --------------------------------------------------

@pytest.fixture
def following_policy():

    return TrimmingPolicy(
        operation=TrimOperation.UNFOLLOW_ACCOUNTS
    )


@pytest.fixture
def following_manifest(candidate, following_policy):

    candidate.update({
        "is_follower": 0,
        "is_following": 1,
        "is_mutual": 0,
        "in_latest_follower_snapshot": 0,
        "in_latest_following_snapshot": 1,
        "follower_membership_status": "CONFIRMED_ABSENT",
        "following_membership_status": "OBSERVED",
        "is_following_whitelisted": 0,
        "requires_reciprocal_verification": False,
    })

    return create_trimming_manifest(
        batch=pd.DataFrame([candidate]),
        selected_user_ids=[USER_ID],
        policy=following_policy,
        batch_fingerprint="following-test-batch",
        reference_time=REFERENCE_TIME,
    )


def test_following_preflight(
        following_manifest,
        following_policy,
):

    result = prepare(
        following_manifest,
        following_policy,
    )

    assert result.eligible

    assert (
            "Historical engagement coverage may be incomplete"
            not in result.warnings
    )


def test_following_uses_directional_snapshot(
        following_manifest,
        following_policy,
        snapshot,
        monkeypatch,
):

    requested = []

    def load_snapshot(relationship):

        requested.append(relationship)

        return snapshot.copy()

    monkeypatch.setattr(
        orchestration,
        "load_latest_snapshot",
        load_snapshot,
    )

    result = prepare(
        following_manifest,
        following_policy,
    )

    assert result.eligible
    assert requested == ["following", "following"]


def test_following_whitelist_protection(
        following_manifest,
        following_policy,
        candidate,
):

    candidate["is_following_whitelisted"] = 1

    result = prepare(
        following_manifest,
        following_policy,
    )

    assert not result.eligible
    assert "Whitelisted account" in result.blockers


def test_following_without_warnings(
        following_manifest,
        following_policy,
        snapshot,
):

    snapshot["status"] = "SUCCESS"
    snapshot["is_complete"] = 1

    result = prepare(
        following_manifest,
        following_policy,
        warnings_acknowledged=False,
    )

    assert result.eligible
    assert not result.warnings


# --------------------------------------------------
# INPUT VALIDATION
# --------------------------------------------------

def test_invalid_user_id(manifest, policy):

    with pytest.raises(ValueError):

        prepare(
            manifest,
            policy,
            user_id="invalid",
        )


def test_invalid_policy(manifest):

    with pytest.raises(TypeError):

        prepare(manifest, None)


def test_invalid_acknowledgment(manifest, policy):

    with pytest.raises(TypeError):

        prepare(
            manifest,
            policy,
            warnings_acknowledged="yes",
        )


def test_naive_reference_time(manifest, policy):

    with pytest.raises(ValueError):

        prepare(
            manifest,
            policy,
            reference_time=datetime(2026, 12, 12),
        )
