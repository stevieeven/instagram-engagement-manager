
"""Tests for audience trimming batch validation."""

import pandas as pd
import pytest

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
)

from src.trimming_validation import (
    ValidationStatus,
    validate_trim_account,
    validate_trimming_batch,
    confirm_trimming_batch,
)


@pytest.fixture(params=list(TrimOperation))
def policy(request):

    return TrimmingPolicy(
        operation=request.param
    )


@pytest.fixture
def account(policy):

    row = {
        "user_id": "100",
        "username": "test_account",
        "identity_status": "MATCHED",
        "trim_status": "CANDIDATE",
        "is_mutual": None,
        "is_follower_whitelisted": 0,
        "is_following_whitelisted": 0,
    }

    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:

        row.update({
            "is_follower": 1,
            "in_latest_follower_snapshot": 1,
            "follower_membership_status": "OBSERVED",
            "is_following": None,
            "in_latest_following_snapshot": 0,
            "following_membership_status": "UNKNOWN",
        })

    else:

        row.update({
            "is_following": 1,
            "in_latest_following_snapshot": 1,
            "following_membership_status": "OBSERVED",
            "is_follower": None,
            "in_latest_follower_snapshot": 0,
            "follower_membership_status": "UNKNOWN",
        })

    return pd.Series(row)


def target_direction(policy):

    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:
        return "follower"

    return "following"


def reciprocal_direction(policy):

    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:
        return "following"

    return "follower"


def make_batch(account, count=3):

    records = []

    for index in range(count):

        row = account.copy()

        row["user_id"] = str(100 + index)
        row["username"] = f"account_{index}"

        records.append(row)

    return pd.DataFrame(records)


# --------------------------------------------------
# RECIPROCAL MEMBERSHIP
# --------------------------------------------------


def test_unknown_reciprocal_membership_is_advisory(
        account,
        policy,
):

    result = validate_trim_account(account, policy)

    assert result.status == (
        ValidationStatus.PASS_WITH_WARNINGS
    )

    assert not result.blockers

    assert (
            "Reciprocal membership not confirmed"
            in result.warnings
    )


def test_unverified_membership_is_advisory(
        account,
        policy,
):

    direction = reciprocal_direction(policy)

    account[f"{direction}_membership_status"] = (
        "UNVERIFIED"
    )

    result = validate_trim_account(account, policy)

    assert result.status == (
        ValidationStatus.PASS_WITH_WARNINGS
    )


def test_confirmed_non_mutual_passes(account, policy):

    direction = reciprocal_direction(policy)

    account[f"is_{direction}"] = 0

    account[f"{direction}_membership_status"] = (
        "CONFIRMED_ABSENT"
    )

    account["is_mutual"] = 0

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.PASS

    assert not result.warnings
    assert not result.blockers


def test_known_mutual_blocked(account, policy):

    account["is_mutual"] = 1

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED

    assert "Protected mutual connection" in result.blockers


def test_observed_reciprocal_membership_blocked(
        account,
        policy,
):

    direction = reciprocal_direction(policy)

    account[f"in_latest_{direction}_snapshot"] = 1

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED


def test_mutual_protection_can_be_disabled(
        account,
        policy,
):

    account["is_mutual"] = 1

    updated_policy = TrimmingPolicy(
        operation=policy.operation,
        protect_mutual_connections=False,
    )

    result = validate_trim_account(
        account,
        updated_policy,
    )

    assert result.status == (
        ValidationStatus.PASS_WITH_WARNINGS
    )

    assert not result.blockers


# --------------------------------------------------
# HARD BLOCKERS
# --------------------------------------------------


@pytest.mark.parametrize(
    "user_id",
    [None, "", " "],
)
def test_missing_identity_blocked(
        account,
        policy,
        user_id,
):

    account["user_id"] = user_id

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED


def test_unresolved_identity_blocked(account, policy):

    account["identity_status"] = "UNMATCHED"

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED


def test_non_candidate_blocked(account, policy):

    account["trim_status"] = "PROTECTED"

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED


def test_target_relationship_missing(account, policy):

    direction = target_direction(policy)

    account[f"is_{direction}"] = 0

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED


def test_target_not_in_latest_snapshot(account, policy):

    direction = target_direction(policy)

    account[f"in_latest_{direction}_snapshot"] = 0

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED


def test_target_membership_unverified(account, policy):

    direction = target_direction(policy)

    account[f"{direction}_membership_status"] = (
        "UNVERIFIED"
    )

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED


def test_whitelisted_account_blocked(account, policy):

    direction = target_direction(policy)

    account[f"is_{direction}_whitelisted"] = 1

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED


def test_whitelist_protection_is_mandatory(
        account,
        policy,
):

    direction = target_direction(policy)

    account[f"is_{direction}_whitelisted"] = 1

    updated_policy = TrimmingPolicy(
        operation=policy.operation,
        protect_whitelisted_accounts=False,
    )

    result = validate_trim_account(
        account,
        updated_policy,
    )

    assert result.status == ValidationStatus.BLOCKED


def test_unknown_whitelist_status_blocked(
        account,
        policy,
):

    direction = target_direction(policy)

    account[f"is_{direction}_whitelisted"] = None

    result = validate_trim_account(account, policy)

    assert result.status == ValidationStatus.BLOCKED


# --------------------------------------------------
# BATCH VALIDATION
# --------------------------------------------------


def test_batch_with_uncertain_accounts_is_reviewable(
        account,
        policy,
):

    batch = make_batch(account, count=25)

    result = validate_trimming_batch(batch, policy)

    assert result.selected_count == 25
    assert result.blocked_count == 0
    assert result.warning_count == 25
    assert result.reviewable_count == 25

    assert result.status == (
        ValidationStatus.PASS_WITH_WARNINGS
    )

    assert result.can_confirm


def test_single_blocker_blocks_batch(account, policy):

    batch = make_batch(account)

    batch.loc[0, "identity_status"] = "UNMATCHED"

    result = validate_trimming_batch(batch, policy)

    assert result.blocked_count == 1
    assert result.reviewable_count == 2
    assert not result.can_confirm


def test_empty_batch_blocked(policy):

    result = validate_trimming_batch(
        pd.DataFrame(),
        policy,
    )

    assert result.status == ValidationStatus.BLOCKED
    assert not result.can_confirm


def test_duplicate_ids_block_batch(account, policy):

    batch = make_batch(account)

    batch.loc[1, "user_id"] = batch.loc[0, "user_id"]

    result = validate_trimming_batch(batch, policy)

    assert "Duplicate account IDs" in result.batch_blockers

    assert not result.can_confirm


def test_batch_size_limit(account, policy):

    batch = make_batch(account, count=26)

    result = validate_trimming_batch(batch, policy)

    assert not result.can_confirm


def test_missing_user_id_column(account, policy):

    batch = make_batch(account).drop(columns=["user_id"])

    result = validate_trimming_batch(batch, policy)

    assert not result.can_confirm


def test_batch_validation_does_not_modify_input(
        account,
        policy,
):

    batch = make_batch(account)

    original = batch.copy(deep=True)

    validate_trimming_batch(batch, policy)

    pd.testing.assert_frame_equal(batch, original)


# --------------------------------------------------
# BATCH CONFIRMATION
# --------------------------------------------------


def test_warnings_require_acknowledgment(
        account,
        policy,
):

    result = validate_trimming_batch(
        make_batch(account),
        policy,
    )

    assert not confirm_trimming_batch(result)


def test_acknowledged_warnings_allow_confirmation(
        account,
        policy,
):

    result = validate_trimming_batch(
        make_batch(account),
        policy,
    )

    assert confirm_trimming_batch(
        result,
        warnings_acknowledged=True,
    )


def test_blockers_cannot_be_overridden(
        account,
        policy,
):

    batch = make_batch(account)

    batch.loc[0, "identity_status"] = "UNMATCHED"

    result = validate_trimming_batch(batch, policy)

    assert not confirm_trimming_batch(
        result,
        warnings_acknowledged=True,
    )


def test_clean_batch_requires_no_warning_acknowledgment(
        account,
        policy,
):

    direction = reciprocal_direction(policy)

    account[f"is_{direction}"] = 0

    account[f"{direction}_membership_status"] = (
        "CONFIRMED_ABSENT"
    )

    account["is_mutual"] = 0

    result = validate_trimming_batch(
        make_batch(account),
        policy,
    )

    assert result.status == ValidationStatus.PASS

    assert confirm_trimming_batch(result)


def test_invalid_acknowledgment_type(account, policy):

    result = validate_trimming_batch(
        make_batch(account),
        policy,
    )

    with pytest.raises(TypeError):

        confirm_trimming_batch(
            result,
            warnings_acknowledged="yes",
        )
