
"""Tests for persistent relationship action history."""

import sqlite3

import pytest

from dataclasses import replace

from src import database

from src.action_history import (
    ExecutionSource,
    record_action,
    get_action,
    get_action_history,
)

from src.trimming_execution import (
    ExecutionResult,
    ExecutionStatus,
    RelationshipState,
)

from src.trimming_policy import TrimOperation


USER_ID = "123456"

STARTED_AT = "2026-12-11T20:00:00+00:00"
VERIFIED_AT = "2026-12-11T20:00:05+00:00"
COMPLETED_AT = "2026-12-11T20:00:06+00:00"


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):

    monkeypatch.setattr(
        database,
        "DB_PATH",
        tmp_path / "test_instagram.db",
        )

    database.initialize_database()

    conn = database.get_connection()

    try:

        with conn:

            conn.execute(
                """
                INSERT INTO users (
                    user_id,
                    username,
                    first_seen_at,
                    last_seen_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    USER_ID,
                    "test_account",
                    STARTED_AT,
                    STARTED_AT,
                ),
            )

    finally:

        conn.close()


@pytest.fixture
def completed_result():

    return ExecutionResult(
        user_id=USER_ID,
        operation=TrimOperation.REMOVE_FOLLOWERS,
        status=ExecutionStatus.COMPLETED,
        message="Verified follower removal",
        started_at=STARTED_AT,
        completed_at=COMPLETED_AT,
        before=RelationshipState(
            following=False,
            followed_by=True,
        ),
        after=RelationshipState(
            following=False,
            followed_by=False,
        ),
    )


def persist(result, **overrides):

    arguments = {
        "source": ExecutionSource.MANUAL,
        "verified_at": VERIFIED_AT,
    }

    arguments.update(overrides)

    return record_action(result, **arguments)


# --------------------------------------------------
# PERSISTENCE
# --------------------------------------------------


def test_empty_history():

    assert get_action_history() == []


def test_record_completed_action(completed_result):

    action_id = persist(completed_result)

    assert action_id > 0

    action = get_action(action_id)

    assert action["user_id"] == USER_ID
    assert action["username"] == "test_account"
    assert action["operation"] == "REMOVE_FOLLOWERS"
    assert action["status"] == "COMPLETED"
    assert action["execution_source"] == "MANUAL"


def test_relationship_evidence_persisted(completed_result):

    action = get_action(persist(completed_result))

    assert action["following_before"] == 0
    assert action["followed_by_before"] == 1
    assert action["following_after"] == 0
    assert action["followed_by_after"] == 0


def test_timestamps_persisted(completed_result):

    action = get_action(persist(completed_result))

    assert action["started_at"] == STARTED_AT
    assert action["completed_at"] == COMPLETED_AT
    assert action["verified_at"] == VERIFIED_AT
    assert action["recorded_at"] is not None


def test_api_execution_source(completed_result):

    action_id = persist(
        completed_result,
        source=ExecutionSource.API,
    )

    assert get_action(action_id)["execution_source"] == "API"


def test_manifest_fingerprint_persisted(completed_result):

    action_id = persist(
        completed_result,
        manifest_fingerprint="test-fingerprint",
    )

    assert (
            get_action(action_id)["manifest_fingerprint"]
            == "test-fingerprint"
    )


def test_manifest_fingerprint_optional(completed_result):

    action = get_action(persist(completed_result))

    assert action["manifest_fingerprint"] is None


def test_unfollow_action(completed_result):

    result = replace(
        completed_result,
        operation=TrimOperation.UNFOLLOW_ACCOUNTS,
        before=RelationshipState(
            following=True,
            followed_by=False,
        ),
    )

    action = get_action(persist(result))

    assert action["operation"] == "UNFOLLOW_ACCOUNTS"
    assert action["following_before"] == 1
    assert action["following_after"] == 0


def test_multiple_actions_preserve_history(completed_result):

    first_id = persist(completed_result)
    second_id = persist(completed_result)

    assert first_id != second_id
    assert len(get_action_history()) == 2


# --------------------------------------------------
# OUTCOME VALIDATION
# --------------------------------------------------


@pytest.mark.parametrize("field", ["before", "after"])
def test_completed_action_requires_evidence(
        completed_result,
        field,
):

    result = replace(
        completed_result,
        **{field: None},
    )

    with pytest.raises(ValueError):

        persist(result)

    assert get_action_history() == []


def test_completed_action_requires_verification(
        completed_result,
):

    with pytest.raises(ValueError):

        persist(
            completed_result,
            verified_at=None,
        )


def test_completed_action_requires_prior_membership(
        completed_result,
):

    result = replace(
        completed_result,
        before=RelationshipState(False, False),
    )

    with pytest.raises(ValueError):

        persist(result)


def test_completed_action_requires_target_absence(
        completed_result,
):

    result = replace(
        completed_result,
        after=RelationshipState(False, True),
    )

    with pytest.raises(ValueError):

        persist(result)


def test_already_absent_action(completed_result):

    result = replace(
        completed_result,
        status=ExecutionStatus.ALREADY_ABSENT,
        before=RelationshipState(False, False),
        after=None,
    )

    action = get_action(persist(result))

    assert action["status"] == "ALREADY_ABSENT"
    assert action["followed_by_before"] == 0
    assert action["followed_by_after"] is None


def test_already_absent_requires_evidence(
        completed_result,
):

    result = replace(
        completed_result,
        status=ExecutionStatus.ALREADY_ABSENT,
        before=None,
        after=None,
    )

    with pytest.raises(ValueError):

        persist(result)


def test_already_absent_rejects_present_relationship(
        completed_result,
):

    result = replace(
        completed_result,
        status=ExecutionStatus.ALREADY_ABSENT,
        after=None,
    )

    with pytest.raises(ValueError):

        persist(result)


def test_already_absent_requires_verification(
        completed_result,
):

    result = replace(
        completed_result,
        status=ExecutionStatus.ALREADY_ABSENT,
        before=RelationshipState(False, False),
        after=None,
    )

    with pytest.raises(ValueError):

        persist(result, verified_at=None)


@pytest.mark.parametrize(
    "status",
    [
        ExecutionStatus.BLOCKED,
        ExecutionStatus.CANCELLED,
        ExecutionStatus.FAILED,
        ExecutionStatus.OUTCOME_UNKNOWN,
    ],
)
def test_noncompleted_outcomes_persist(
        completed_result,
        status,
):

    result = replace(
        completed_result,
        status=status,
        before=None,
        after=None,
    )

    action_id = persist(
        result,
        verified_at=None,
    )

    action = get_action(action_id)

    assert action["status"] == status.value
    assert action["verified_at"] is None


# --------------------------------------------------
# TIMESTAMP VALIDATION
# --------------------------------------------------


def test_completion_cannot_precede_start(
        completed_result,
):

    result = replace(
        completed_result,
        completed_at="2026-12-10T20:00:00+00:00",
    )

    with pytest.raises(ValueError):

        persist(result)


def test_verification_cannot_precede_start(
        completed_result,
):

    with pytest.raises(ValueError):

        persist(
            completed_result,
            verified_at="2026-12-10T20:00:00+00:00",
        )


def test_verification_cannot_follow_completion(
        completed_result,
):

    with pytest.raises(ValueError):

        persist(
            completed_result,
            verified_at="2026-12-12T20:00:00+00:00",
        )


def test_naive_timestamp_rejected(completed_result):

    result = replace(
        completed_result,
        started_at="2026-12-11T20:00:00",
    )

    with pytest.raises(ValueError):

        persist(result)


def test_timestamp_normalized_to_utc(completed_result):

    result = replace(
        completed_result,
        started_at="2026-12-11T14:00:00-06:00",
    )

    action = get_action(persist(result))

    assert action["started_at"] == STARTED_AT


# --------------------------------------------------
# RETRIEVAL
# --------------------------------------------------


def test_history_newest_first(completed_result):

    first_id = persist(completed_result)
    second_id = persist(completed_result)

    history = get_action_history()

    assert history[0]["action_id"] == second_id
    assert history[1]["action_id"] == first_id


def test_history_filtered_by_user(completed_result):

    persist(completed_result)

    assert len(get_action_history(user_id=USER_ID)) == 1
    assert get_action_history(user_id="999999") == []


def test_history_filtered_by_operation(completed_result):

    persist(completed_result)

    assert len(
        get_action_history(
            operation=TrimOperation.REMOVE_FOLLOWERS,
        )
    ) == 1

    assert get_action_history(
        operation=TrimOperation.UNFOLLOW_ACCOUNTS,
    ) == []


def test_history_limit(completed_result):

    for _ in range(3):

        persist(completed_result)

    assert len(get_action_history(limit=2)) == 2


def test_missing_action_returns_none():

    assert get_action(999999) is None


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_history_limit(limit):

    with pytest.raises(ValueError):

        get_action_history(limit=limit)


@pytest.mark.parametrize("action_id", [0, -1, True, 1.5])
def test_invalid_action_id(action_id):

    with pytest.raises(ValueError):

        get_action(action_id)


# --------------------------------------------------
# DATABASE INTEGRITY
# --------------------------------------------------


def test_unknown_user_rejected(completed_result):

    result = replace(
        completed_result,
        user_id="999999",
    )

    with pytest.raises(sqlite3.IntegrityError):

        persist(result)

    assert get_action_history() == []


def test_invalid_execution_source(completed_result):

    with pytest.raises(TypeError):

        persist(
            completed_result,
            source="INVALID",
        )


def test_empty_fingerprint_rejected(completed_result):

    with pytest.raises(ValueError):

        persist(
            completed_result,
            manifest_fingerprint=" ",
        )


def test_invalid_relationship_state(completed_result):

    result = replace(
        completed_result,
        before=RelationshipState(
            following="false",
            followed_by=True,
        ),
    )

    with pytest.raises(ValueError):

        persist(result)


def test_action_does_not_delete_user(completed_result):

    persist(completed_result)

    conn = database.get_connection()

    try:

        user = conn.execute(
            "SELECT * FROM users WHERE user_id = ?",
            (USER_ID,),
        ).fetchone()

        assert user is not None
        assert user["username"] == "test_account"

    finally:

        conn.close()


def test_database_integrity(completed_result):

    persist(completed_result)

    conn = database.get_connection()

    try:

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    finally:

        conn.close()
