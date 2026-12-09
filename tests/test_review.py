import pytest

from src import database

from src.review import (
    ReviewDecision,
    save_review_decision,
    get_review_decision,
    get_review_decisions,
    reset_review_decision,
)

from src.whitelist import add_to_whitelist


@pytest.fixture
def test_db(tmp_path, monkeypatch):

    db_path = tmp_path / "test_instagram.db"

    monkeypatch.setattr(
        database,
        "DB_PATH",
        db_path,
    )

    database.initialize_database()

    conn = database.get_connection()

    try:

        with conn:

            conn.executemany(
                """
                INSERT INTO users (
                    user_id,
                    username,
                    first_seen_at,
                    last_seen_at
                )
                VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        "100",
                        "test_user_one",
                        "2026-01-01",
                        "2026-12-01",
                    ),
                    (
                        "200",
                        "test_user_two",
                        "2026-01-01",
                        "2026-12-01",
                    ),
                ],
            )

            conn.executemany(
                """
                INSERT INTO followers (
                    user_id,
                    first_seen_at,
                    last_seen_at,
                    is_current,
                    is_whitelisted
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        "100",
                        "2026-01-01",
                        "2026-12-01",
                        1,
                        0,
                    ),
                    (
                        "200",
                        "2026-01-01",
                        "2026-12-01",
                        1,
                        0,
                    ),
                ],
            )

    finally:

        conn.close()

    return db_path


def test_implicit_pending_decision(test_db):

    result = get_review_decision("100")

    assert result["decision"] == "PENDING"
    assert result["notes"] == ""
    assert result["created_at"] is None
    assert result["updated_at"] is None


def test_empty_review_directory(test_db):

    assert get_review_decisions() == []


@pytest.mark.parametrize(
    "decision",
    [
        ReviewDecision.PENDING,
        ReviewDecision.KEEP,
        ReviewDecision.REMOVE_CANDIDATE,
        ReviewDecision.DEFERRED,
    ],
)
def test_save_valid_decision(test_db, decision):

    save_review_decision("100", decision)

    result = get_review_decision("100")

    assert result["decision"] == decision.value
    assert result["created_at"] is not None
    assert result["updated_at"] is not None


def test_save_string_decision(test_db):

    save_review_decision("100", "KEEP")

    assert get_review_decision("100")["decision"] == "KEEP"


def test_save_review_notes(test_db):

    save_review_decision(
        "100",
        ReviewDecision.KEEP,
        "Personal connection",
    )

    result = get_review_decision("100")

    assert result["notes"] == "Personal connection"


def test_notes_are_trimmed(test_db):

    save_review_decision(
        "100",
        ReviewDecision.KEEP,
        "  Personal connection  ",
    )

    assert (
            get_review_decision("100")["notes"]
            == "Personal connection"
    )


def test_update_existing_decision(test_db):

    save_review_decision(
        "100",
        ReviewDecision.DEFERRED,
        "Review later",
    )

    save_review_decision(
        "100",
        ReviewDecision.KEEP,
        "Reviewed",
    )

    result = get_review_decision("100")

    assert result["decision"] == "KEEP"
    assert result["notes"] == "Reviewed"

    assert len(get_review_decisions()) == 1


def test_original_created_at_is_preserved(test_db):

    save_review_decision("100", ReviewDecision.KEEP)

    original = get_review_decision("100")

    save_review_decision(
        "100",
        ReviewDecision.DEFERRED,
    )

    updated = get_review_decision("100")

    assert updated["created_at"] == original["created_at"]

    assert updated["updated_at"] >= original["updated_at"]


def test_reset_review_decision(test_db):

    save_review_decision("100", ReviewDecision.KEEP)

    reset_review_decision("100")

    result = get_review_decision("100")

    assert result["decision"] == "PENDING"
    assert result["notes"] == ""
    assert get_review_decisions() == []


def test_reset_is_idempotent(test_db):

    reset_review_decision("100")
    reset_review_decision("100")

    assert get_review_decisions() == []


def test_unknown_follower_is_rejected(test_db):

    with pytest.raises(ValueError):

        save_review_decision(
            "999",
            ReviewDecision.KEEP,
        )

    assert get_review_decisions() == []


def test_invalid_decision_is_rejected(test_db):

    with pytest.raises(ValueError):

        save_review_decision("100", "INVALID")

    assert get_review_decisions() == []


def test_invalid_user_id_is_rejected(test_db):

    with pytest.raises(ValueError):

        save_review_decision(
            "",
            ReviewDecision.KEEP,
        )


def test_invalid_notes_are_rejected(test_db):

    with pytest.raises(TypeError):

        save_review_decision(
            "100",
            ReviewDecision.KEEP,
            None,
        )

    assert get_review_decisions() == []


def test_other_followers_are_unaffected(test_db):

    save_review_decision("100", ReviewDecision.KEEP)

    assert (
            get_review_decision("200")["decision"]
            == "PENDING"
    )


def test_get_all_review_decisions(test_db):

    save_review_decision("100", ReviewDecision.KEEP)

    save_review_decision(
        "200",
        ReviewDecision.DEFERRED,
    )

    results = get_review_decisions()

    assert len(results) == 2

    assert {
               row["user_id"]
               for row in results
           } == {"100", "200"}


def test_review_survives_username_change(test_db):

    save_review_decision("100", ReviewDecision.KEEP)

    conn = database.get_connection()

    try:

        with conn:

            conn.execute(
                """
                UPDATE users
                SET username = ?
                WHERE user_id = ?
                """,
                ("renamed_account", "100"),
            )

    finally:

        conn.close()

    result = get_review_decisions()[0]

    assert result["username"] == "renamed_account"
    assert result["decision"] == "KEEP"


def test_review_does_not_overwrite_whitelist(test_db):

    add_to_whitelist("100")

    save_review_decision(
        "100",
        ReviewDecision.REMOVE_CANDIDATE,
    )

    conn = database.get_connection()

    try:

        row = conn.execute(
            """
            SELECT is_whitelisted
            FROM followers
            WHERE user_id = ?
            """,
            ("100",),
        ).fetchone()

        assert row["is_whitelisted"] == 1

    finally:

        conn.close()


def test_invalid_update_preserves_existing_decision(test_db):

    save_review_decision(
        "100",
        ReviewDecision.KEEP,
        "Retain account",
    )

    with pytest.raises(ValueError):

        save_review_decision("100", "INVALID")

    result = get_review_decision("100")

    assert result["decision"] == "KEEP"
    assert result["notes"] == "Retain account"


def test_sql_injection_is_rejected(test_db):

    with pytest.raises(ValueError):

        save_review_decision(
            "' OR 1=1 --",
            ReviewDecision.KEEP,
        )

    assert get_review_decisions() == []