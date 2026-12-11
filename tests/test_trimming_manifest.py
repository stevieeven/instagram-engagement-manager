
"""Tests for dry-run trimming manifests."""

import copy
import json

from datetime import datetime, timezone

import pandas as pd
import pytest

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
)

from src.trimming_manifest import (
    MANIFEST_VERSION,
    create_trimming_manifest,
    calculate_manifest_fingerprint,
    verify_manifest_fingerprint,
    serialize_manifest,
)


REFERENCE_TIME = datetime(
    2026, 12, 11, 12, 0,
    tzinfo=timezone.utc,
)

BATCH_FINGERPRINT = "test-batch-fingerprint"


@pytest.fixture
def batch():

    return pd.DataFrame([
        {
            "user_id": "100",
            "username": "account_a",
            "candidate_rank": 1,
            "trim_status": "CANDIDATE",
            "trim_reason": "Within selected criteria",
            "requires_reciprocal_verification": True,
        },
        {
            "user_id": "200",
            "username": "account_b",
            "candidate_rank": 2,
            "trim_status": "CANDIDATE",
            "trim_reason": "Within selected criteria",
            "requires_reciprocal_verification": False,
        },
        {
            "user_id": "300",
            "username": "account_c",
            "candidate_rank": 3,
            "trim_status": "CANDIDATE",
            "trim_reason": "Within selected criteria",
            "requires_reciprocal_verification": True,
        },
    ])


@pytest.fixture
def policy():

    return TrimmingPolicy(
        operation=TrimOperation.UNFOLLOW_ACCOUNTS
    )


def make_manifest(
        batch,
        policy,
        selected_ids=None,
):

    if selected_ids is None:
        selected_ids = ["100", "200"]

    return create_trimming_manifest(
        batch=batch,
        selected_user_ids=selected_ids,
        policy=policy,
        batch_fingerprint=BATCH_FINGERPRINT,
        reference_time=REFERENCE_TIME,
    )


# --------------------------------------------------
# MANIFEST GENERATION
# --------------------------------------------------


def test_manifest_version(batch, policy):

    manifest = make_manifest(batch, policy)

    assert manifest["manifest_version"] == (
        MANIFEST_VERSION
    )


def test_manifest_is_dry_run(batch, policy):

    manifest = make_manifest(batch, policy)

    assert manifest["status"] == "DRY_RUN"
    assert manifest["execution_authorized"] is False


@pytest.mark.parametrize(
    "operation",
    list(TrimOperation),
)
def test_manifest_supports_both_operations(
        batch,
        operation,
):

    policy = TrimmingPolicy(
        operation=operation
    )

    manifest = make_manifest(batch, policy)

    assert manifest["operation"] == operation.value


def test_manifest_selection_counts(batch, policy):

    manifest = make_manifest(batch, policy)

    assert manifest["proposed_batch_count"] == 3
    assert manifest["selected_count"] == 2
    assert manifest["deselected_count"] == 1
    assert manifest["verification_required_count"] == 1


def test_manifest_contains_only_selected_accounts(
        batch,
        policy,
):

    manifest = make_manifest(
        batch,
        policy,
        ["100", "300"],
    )

    assert [
               account["user_id"]
               for account in manifest["accounts"]
           ] == ["100", "300"]


def test_manifest_preserves_candidate_ranking(
        batch,
        policy,
):

    manifest = make_manifest(
        batch,
        policy,
        ["300", "100"],
    )

    assert [
               account["candidate_rank"]
               for account in manifest["accounts"]
           ] == [1, 3]


def test_manifest_creation_timestamp(batch, policy):

    manifest = make_manifest(batch, policy)

    assert manifest["created_at"] == (
        REFERENCE_TIME.isoformat()
    )


def test_manifest_batch_fingerprint(batch, policy):

    manifest = make_manifest(batch, policy)

    assert manifest["batch_fingerprint"] == (
        BATCH_FINGERPRINT
    )


def test_manifest_contains_policy(batch, policy):

    manifest = make_manifest(batch, policy)

    assert manifest["policy"]["max_batch_size"] == 25

    assert manifest["policy"][
               "minimum_following_age_days"
           ] == 365


def test_missing_verification_requires_review(
        batch,
        policy,
):

    batch["requires_reciprocal_verification"] = (
        batch["requires_reciprocal_verification"]
        .astype("object")
    )

    batch.loc[
        batch["user_id"].eq("200"),
        "requires_reciprocal_verification",
    ] = None

    manifest = make_manifest(batch, policy)

    assert manifest[
               "verification_required_count"
           ] == 2


def test_manifest_does_not_modify_batch(
        batch,
        policy,
):

    original = batch.copy(deep=True)

    make_manifest(batch, policy)

    pd.testing.assert_frame_equal(
        batch,
        original,
    )


# --------------------------------------------------
# INPUT VALIDATION
# --------------------------------------------------


def test_empty_selection_rejected(batch, policy):

    with pytest.raises(ValueError):

        make_manifest(
            batch,
            policy,
            [],
        )


def test_duplicate_selection_rejected(batch, policy):

    with pytest.raises(ValueError):

        make_manifest(
            batch,
            policy,
            ["100", "100"],
        )


def test_unknown_account_rejected(batch, policy):

    with pytest.raises(ValueError):

        make_manifest(
            batch,
            policy,
            ["999"],
        )


def test_string_selection_rejected(batch, policy):

    with pytest.raises(TypeError):

        make_manifest(
            batch,
            policy,
            "100",
        )


def test_non_string_user_id_rejected(batch, policy):

    with pytest.raises(TypeError):

        make_manifest(
            batch,
            policy,
            [100],
        )


def test_empty_user_id_rejected(batch, policy):

    with pytest.raises(ValueError):

        make_manifest(
            batch,
            policy,
            [""],
        )


def test_selection_exceeds_batch_limit(batch):

    policy = TrimmingPolicy(
        max_batch_size=1
    )

    with pytest.raises(ValueError):

        make_manifest(
            batch,
            policy,
            ["100", "200"],
        )


def test_duplicate_batch_ids_rejected(batch, policy):

    batch.loc[1, "user_id"] = "100"

    with pytest.raises(ValueError):

        make_manifest(batch, policy)


@pytest.mark.parametrize(
    "user_id",
    [None, "", " "],
)
def test_invalid_batch_id_rejected(
        batch,
        policy,
        user_id,
):

    batch.loc[0, "user_id"] = user_id

    with pytest.raises(ValueError):

        make_manifest(batch, policy)


def test_missing_required_column_rejected(
        batch,
        policy,
):

    batch = batch.drop(
        columns=["username"]
    )

    with pytest.raises(ValueError):

        make_manifest(batch, policy)


@pytest.mark.parametrize(
    "status",
    ["PROTECTED", "RETAINED", "UNKNOWN", None],
)
def test_non_candidate_rejected(
        batch,
        policy,
        status,
):

    batch.loc[0, "trim_status"] = status

    with pytest.raises(ValueError):

        make_manifest(batch, policy)


@pytest.mark.parametrize(
    "username",
    [None, "", " "],
)
def test_invalid_username_rejected(
        batch,
        policy,
        username,
):

    batch.loc[0, "username"] = username

    with pytest.raises(ValueError):

        make_manifest(batch, policy)


def test_missing_batch_fingerprint_rejected(
        batch,
        policy,
):

    with pytest.raises(ValueError):

        create_trimming_manifest(
            batch=batch,
            selected_user_ids=["100"],
            policy=policy,
            batch_fingerprint="",
            reference_time=REFERENCE_TIME,
        )


def test_invalid_policy_rejected(batch):

    with pytest.raises(TypeError):

        make_manifest(batch, {})


# --------------------------------------------------
# FINGERPRINT VALIDATION
# --------------------------------------------------


def test_manifest_fingerprint_valid(batch, policy):

    manifest = make_manifest(batch, policy)

    assert verify_manifest_fingerprint(manifest)


def test_manifest_fingerprint_deterministic(
        batch,
        policy,
):

    first = make_manifest(batch, policy)
    second = make_manifest(batch, policy)

    assert first["manifest_fingerprint"] == (
        second["manifest_fingerprint"]
    )


def test_selection_order_does_not_change_fingerprint(
        batch,
        policy,
):

    first = make_manifest(
        batch,
        policy,
        ["100", "200"],
    )

    second = make_manifest(
        batch,
        policy,
        ["200", "100"],
    )

    assert first["manifest_fingerprint"] == (
        second["manifest_fingerprint"]
    )


def test_selection_changes_fingerprint(batch, policy):

    first = make_manifest(
        batch,
        policy,
        ["100"],
    )

    second = make_manifest(
        batch,
        policy,
        ["200"],
    )

    assert first["manifest_fingerprint"] != (
        second["manifest_fingerprint"]
    )


def test_policy_changes_fingerprint(batch, policy):

    first = make_manifest(batch, policy)

    updated_policy = TrimmingPolicy(
        operation=TrimOperation.UNFOLLOW_ACCOUNTS,
        minimum_following_age_days=1825,
    )

    second = make_manifest(
        batch,
        updated_policy,
    )

    assert first["manifest_fingerprint"] != (
        second["manifest_fingerprint"]
    )


def test_modified_manifest_fails_verification(
        batch,
        policy,
):

    manifest = make_manifest(batch, policy)

    modified = copy.deepcopy(manifest)

    modified["accounts"][0]["username"] = (
        "different_account"
    )

    assert not verify_manifest_fingerprint(
        modified
    )


def test_missing_manifest_fingerprint(batch, policy):

    manifest = make_manifest(batch, policy)

    del manifest["manifest_fingerprint"]

    assert not verify_manifest_fingerprint(
        manifest
    )


def test_fingerprint_ignores_dictionary_key_order():

    first = {"a": 1, "b": 2}
    second = {"b": 2, "a": 1}

    assert calculate_manifest_fingerprint(first) == (
        calculate_manifest_fingerprint(second)
    )


# --------------------------------------------------
# SERIALIZATION
# --------------------------------------------------


def test_manifest_json_round_trip(batch, policy):

    manifest = make_manifest(batch, policy)

    serialized = serialize_manifest(manifest)

    restored = json.loads(serialized)

    assert verify_manifest_fingerprint(restored)

    assert restored["accounts"] == (
        manifest["accounts"]
    )

    assert restored["status"] == "DRY_RUN"


def test_modified_manifest_cannot_be_serialized(
        batch,
        policy,
):

    manifest = make_manifest(batch, policy)

    manifest["selected_count"] = 999

    with pytest.raises(ValueError):

        serialize_manifest(manifest)


def test_execution_authorization_rejected(
        batch,
        policy,
):

    manifest = make_manifest(batch, policy)

    manifest["execution_authorized"] = True

    del manifest["manifest_fingerprint"]

    manifest["manifest_fingerprint"] = (
        calculate_manifest_fingerprint(manifest)
    )

    with pytest.raises(ValueError):

        serialize_manifest(manifest)


def test_non_dry_run_status_rejected(batch, policy):

    manifest = make_manifest(batch, policy)

    manifest["status"] = "EXECUTION_READY"

    del manifest["manifest_fingerprint"]

    manifest["manifest_fingerprint"] = (
        calculate_manifest_fingerprint(manifest)
    )

    with pytest.raises(ValueError):

        serialize_manifest(manifest)
