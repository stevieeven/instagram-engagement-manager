
"""Tests for controlled relationship execution."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.trimming_policy import TrimOperation

from src.trimming_execution import (
    ExecutionStatus,
    read_relationship,
    execute_relationship_action,
)


USER_ID = "1481131"


def relationship(
        following=False,
        followed_by=True,
        user_id=USER_ID,
):

    return SimpleNamespace(
        user_id=user_id,
        following=following,
        followed_by=followed_by,
        model_fields_set={
            "user_id",
            "following",
            "followed_by",
        },
    )


@pytest.fixture(params=list(TrimOperation))
def operation(request):

    return request.param


@pytest.fixture
def client():

    mock_client = Mock()

    mock_client.user_id = "999999"

    mock_client.user_remove_follower.return_value = True

    mock_client.user_unfollow.return_value = True

    return mock_client


def before_state(operation):

    return relationship(
        following=(
                operation == TrimOperation.UNFOLLOW_ACCOUNTS
        ),
        followed_by=(
                operation == TrimOperation.REMOVE_FOLLOWERS
        ),
    )


def absent_state():

    return relationship(
        following=False,
        followed_by=False,
    )


def action_method(client, operation):

    if operation == TrimOperation.REMOVE_FOLLOWERS:

        return client.user_remove_follower

    return client.user_unfollow


def execute(client, operation, **overrides):

    arguments = {
        "confirmed": True,
        "protect_mutual_connections": True,
        "is_whitelisted": False,
    }

    arguments.update(overrides)

    return execute_relationship_action(
        client,
        USER_ID,
        operation,
        **arguments,
    )


def assert_no_actions(client):

    client.user_remove_follower.assert_not_called()
    client.user_unfollow.assert_not_called()


# --------------------------------------------------
# SUCCESSFUL EXECUTION
# --------------------------------------------------


def test_successful_action(client, operation):

    client.user_friendship_v1.side_effect = [
        before_state(operation),
        absent_state(),
    ]

    result = execute(client, operation)

    assert result.status == ExecutionStatus.COMPLETED

    assert result.action_attempted
    assert result.api_reported_success is True

    assert result.before is not None
    assert result.after is not None

    action_method(
        client,
        operation,
    ).assert_called_once_with(USER_ID)

    assert client.user_friendship_v1.call_count == 2


def test_only_requested_operation_called(
        client,
        operation,
):

    client.user_friendship_v1.side_effect = [
        before_state(operation),
        absent_state(),
    ]

    execute(client, operation)

    if operation == TrimOperation.REMOVE_FOLLOWERS:

        client.user_unfollow.assert_not_called()

    else:

        client.user_remove_follower.assert_not_called()


def test_false_response_but_desired_state_verified(
        client,
        operation,
):

    action_method(
        client,
        operation,
    ).return_value = False

    client.user_friendship_v1.side_effect = [
        before_state(operation),
        absent_state(),
    ]

    result = execute(client, operation)

    assert result.status == ExecutionStatus.COMPLETED
    assert result.api_reported_success is False


# --------------------------------------------------
# AUTHORIZATION AND PROTECTIONS
# --------------------------------------------------


def test_confirmation_required(client, operation):

    result = execute(
        client,
        operation,
        confirmed=False,
    )

    assert result.status == ExecutionStatus.CANCELLED

    assert_no_actions(client)

    client.user_friendship_v1.assert_not_called()


def test_whitelisted_account_blocked(client, operation):

    result = execute(
        client,
        operation,
        is_whitelisted=True,
    )

    assert result.status == ExecutionStatus.BLOCKED

    assert_no_actions(client)


def test_unknown_whitelist_status_blocked(
        client,
        operation,
):

    result = execute(
        client,
        operation,
        is_whitelisted=None,
    )

    assert result.status == ExecutionStatus.BLOCKED

    assert_no_actions(client)


def test_mutual_connection_blocked(client, operation):

    client.user_friendship_v1.return_value = relationship(
        following=True,
        followed_by=True,
    )

    result = execute(client, operation)

    assert result.status == ExecutionStatus.BLOCKED

    assert_no_actions(client)


def test_mutual_protection_can_be_disabled(
        client,
        operation,
):

    client.user_friendship_v1.side_effect = [
        relationship(
            following=True,
            followed_by=True,
        ),
        relationship(
            following=(
                    operation == TrimOperation.REMOVE_FOLLOWERS
            ),
            followed_by=(
                    operation == TrimOperation.UNFOLLOW_ACCOUNTS
            ),
        ),
    ]

    result = execute(
        client,
        operation,
        protect_mutual_connections=False,
    )

    assert result.status == ExecutionStatus.COMPLETED


def test_own_account_blocked(client, operation):

    client.user_id = USER_ID

    result = execute(client, operation)

    assert result.status == ExecutionStatus.BLOCKED

    assert_no_actions(client)


def test_unauthenticated_client_blocked(
        client,
        operation,
):

    client.user_id = None

    result = execute(client, operation)

    assert result.status == ExecutionStatus.BLOCKED

    assert_no_actions(client)


def test_already_absent(client, operation):

    client.user_friendship_v1.return_value = absent_state()

    result = execute(client, operation)

    assert result.status == ExecutionStatus.ALREADY_ABSENT

    assert_no_actions(client)


# --------------------------------------------------
# PRE-ACTION LOOKUP FAILURES
# --------------------------------------------------


def test_missing_relationship_blocks_action(
        client,
        operation,
):

    client.user_friendship_v1.return_value = None

    result = execute(client, operation)

    assert result.status == ExecutionStatus.BLOCKED

    assert_no_actions(client)


def test_lookup_exception_blocks_action(
        client,
        operation,
):

    client.user_friendship_v1.side_effect = RuntimeError(
        "Lookup failed"
    )

    result = execute(client, operation)

    assert result.status == ExecutionStatus.BLOCKED

    assert_no_actions(client)


def test_missing_explicit_fields_block_action(
        client,
        operation,
):

    response = before_state(operation)

    response.model_fields_set.remove("followed_by")

    client.user_friendship_v1.return_value = response

    result = execute(client, operation)

    assert result.status == ExecutionStatus.BLOCKED

    assert_no_actions(client)


def test_response_identity_mismatch(
        client,
        operation,
):

    response = before_state(operation)

    response.user_id = "123456"

    client.user_friendship_v1.return_value = response

    result = execute(client, operation)

    assert result.status == ExecutionStatus.BLOCKED

    assert_no_actions(client)


# --------------------------------------------------
# EXECUTION FAILURES AND UNCERTAIN OUTCOMES
# --------------------------------------------------


def test_action_exception_is_unknown(client, operation):

    client.user_friendship_v1.return_value = (
        before_state(operation)
    )

    action_method(
        client,
        operation,
    ).side_effect = RuntimeError("Action interrupted")

    result = execute(client, operation)

    assert result.status == ExecutionStatus.OUTCOME_UNKNOWN

    assert result.action_attempted

    action_method(
        client,
        operation,
    ).assert_called_once()

    assert client.user_friendship_v1.call_count == 1


def test_post_action_lookup_failure(
        client,
        operation,
):

    client.user_friendship_v1.side_effect = [
        before_state(operation),
        None,
    ]

    result = execute(client, operation)

    assert result.status == ExecutionStatus.OUTCOME_UNKNOWN

    assert result.action_attempted
    assert result.after is None


def test_false_response_and_relationship_remains(
        client,
        operation,
):

    action_method(
        client,
        operation,
    ).return_value = False

    client.user_friendship_v1.side_effect = [
        before_state(operation),
        before_state(operation),
    ]

    result = execute(client, operation)

    assert result.status == ExecutionStatus.FAILED


def test_success_response_conflicts_with_relationship(
        client,
        operation,
):

    client.user_friendship_v1.side_effect = [
        before_state(operation),
        before_state(operation),
    ]

    result = execute(client, operation)

    assert result.status == ExecutionStatus.OUTCOME_UNKNOWN


def test_unexpected_response_is_not_trusted(
        client,
        operation,
):

    action_method(
        client,
        operation,
    ).return_value = None

    client.user_friendship_v1.side_effect = [
        before_state(operation),
        before_state(operation),
    ]

    result = execute(client, operation)

    assert result.status == ExecutionStatus.OUTCOME_UNKNOWN

    assert result.api_reported_success is None


# --------------------------------------------------
# INPUT VALIDATION
# --------------------------------------------------


@pytest.mark.parametrize(
    "user_id",
    ["", " ", "abc", "12.5"],
)
def test_invalid_user_id(client, user_id):

    with pytest.raises(ValueError):

        execute_relationship_action(
            client,
            user_id,
            TrimOperation.REMOVE_FOLLOWERS,
        )

    assert_no_actions(client)


def test_invalid_operation(client):

    with pytest.raises(TypeError):

        execute_relationship_action(
            client,
            USER_ID,
            "INVALID",
        )

    assert_no_actions(client)


def test_invalid_confirmation(client):

    with pytest.raises(TypeError):

        execute_relationship_action(
            client,
            USER_ID,
            TrimOperation.REMOVE_FOLLOWERS,
            confirmed="yes",
        )

    assert_no_actions(client)


def test_relationship_state_properties(client):

    client.user_friendship_v1.return_value = relationship(
        following=True,
        followed_by=True,
    )

    state = read_relationship(client, USER_ID)

    assert state.following is True
    assert state.followed_by is True
    assert state.is_mutual is True
