
import pytest

from src import database

from src.following_review import (
    FollowingReviewDecision,
    save_following_review_decision,
    get_following_review_decision,
    get_following_review_decisions,
    reset_following_review_decision,
)

from src.review import (
    save_review_decision,
    get_review_decision,
)

from src.following_whitelist import (
    add_to_following_whitelist,
)


@pytest.fixture
def test_db(tmp_path, monkeypatch):

    db_path = tmp_path / "test_instagram.db"

    monkeypatch.setattr(database, "DB_PATH", db_path)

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
                    ("100", "mutual_user", "2026-01-01", "2026-12-01"),
                    ("200", "following_only", "2026-01-01", "2026-12-01"),
                    ("300", "follower_only", "2026-01-01", "2026-12-01"),
                    ("400", "historical_following", "2026-01-01", "2026-12-01"),
                ],
            )

            conn.executemany(
                """
                INSERT INTO following (
                    user_id,
                    first_seen_at,
                    last_seen_at,
                    is_current,
                    is_whitelisted
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    ("100", "2026-01-01", "2026-12-01", 1, 0),
                    ("200", "2026-01-01", "2026-12-01", 1, 0),
                    ("400", "2026-01-01", "2026-12-01", 0, 0),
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
                    ("100", "2026-01-01", "2026-12-01", 1, 0),
                    ("300", "2026-01-01", "2026-12-01", 1, 0),
                ],
            )

    finally:

        conn.close()

    return db_path


def test_implicit_pending_decision(test_db):

    result = get_following_review_decision("100")

    assert result["decision"] == "PENDING"
    assert result["notes"] == ""
    assert result["created_at"] is None
    assert result["updated_at"] is None


def test_empty_review_directory(test_db):

    assert get_following_review_decisions() == []


@pytest.mark.parametrize(
    "decision",
    list(FollowingReviewDecision),
)
def test_save_valid_decision(test_db, decision):

    save_following_review_decision("100", decision)

    result = get_following_review_decision("100")

    assert result["decision"] == decision.value
    assert result["created_at"] is not None
    assert result["updated_at"] is not None


def test_save_string_decision(test_db):

    save_following_review_decision("100", "KEEP")

    assert get_following_review_decision("100")["decision"] == "KEEP"


def test_save_review_notes(test_db):

    save_following_review_decision(
        "100", "KEEP", "Personal connection"
    )

    assert (
            get_following_review_decision("100")["notes"]
            == "Personal connection"
    )


def test_notes_are_trimmed(test_db):

    save_following_review_decision(
        "100", "KEEP", "  Personal connection  "
    )

    assert (
            get_following_review_decision("100")["notes"]
            == "Personal connection"
    )


def test_update_existing_decision(test_db):

    save_following_review_decision(
        "100", "DEFERRED", "Review later"
    )

    save_following_review_decision(
        "100", "KEEP", "Reviewed"
    )

    result = get_following_review_decision("100")

    assert result["decision"] == "KEEP"
    assert result["notes"] == "Reviewed"
    assert len(get_following_review_decisions()) == 1


def test_original_created_at_is_preserved(test_db):

    save_following_review_decision("100", "KEEP")

    original = get_following_review_decision("100")

    save_following_review_decision("100", "DEFERRED")

    updated = get_following_review_decision("100")

    assert updated["created_at"] == original["created_at"]
    assert updated["updated_at"] >= original["updated_at"]


def test_reset_review_decision(test_db):

    save_following_review_decision("100", "KEEP")

    reset_following_review_decision("100")

    result = get_following_review_decision("100")

    assert result["decision"] == "PENDING"
    assert result["notes"] == ""
    assert get_following_review_decisions() == []


def test_reset_is_idempotent(test_db):

    reset_following_review_decision("100")
    reset_following_review_decision("100")

    assert get_following_review_decisions() == []


def test_unknown_account_is_rejected(test_db):

    with pytest.raises(ValueError):
        save_following_review_decision("999", "KEEP")

    assert get_following_review_decisions() == []


def test_invalid_decision_is_rejected(test_db):

    with pytest.raises(ValueError):
        save_following_review_decision("100", "INVALID")

    assert get_following_review_decisions() == []


def test_invalid_user_id_is_rejected(test_db):

    with pytest.raises(ValueError):
        save_following_review_decision("", "KEEP")


def test_invalid_notes_are_rejected(test_db):

    with pytest.raises(TypeError):
        save_following_review_decision("100", "KEEP", None)

    assert get_following_review_decisions() == []


def test_other_accounts_are_unaffected(test_db):

    save_following_review_decision("100", "KEEP")

    assert (
            get_following_review_decision("200")["decision"]
            == "PENDING"
    )


def test_get_all_review_decisions(test_db):

    save_following_review_decision("100", "KEEP")
    save_following_review_decision("200", "DEFERRED")

    results = get_following_review_decisions()

    assert len(results) == 2

    assert {
               row["user_id"] for row in results
           } == {"100", "200"}


def test_review_survives_username_change(test_db):

    save_following_review_decision("100", "KEEP")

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

    result = get_following_review_decisions()[0]

    assert result["username"] == "renamed_account"
    assert result["decision"] == "KEEP"


def test_review_does_not_overwrite_whitelist(test_db):

    add_to_following_whitelist("100")

    save_following_review_decision(
        "100", "UNFOLLOW_CANDIDATE"
    )

    conn = database.get_connection()

    try:

        row = conn.execute(
            """
            SELECT is_whitelisted
            FROM following
            WHERE user_id = ?
            """,
            ("100",),
        ).fetchone()

        assert row["is_whitelisted"] == 1

    finally:

        conn.close()


def test_invalid_update_preserves_existing_decision(test_db):

    save_following_review_decision(
        "100", "KEEP", "Retain account"
    )

    with pytest.raises(ValueError):
        save_following_review_decision("100", "INVALID")

    result = get_following_review_decision("100")

    assert result["decision"] == "KEEP"
    assert result["notes"] == "Retain account"


def test_sql_injection_is_rejected(test_db):

    with pytest.raises(ValueError):
        save_following_review_decision(
            "' OR 1=1 --", "KEEP"
        )

    assert get_following_review_decisions() == []


# Bidirectional relationship-specific tests


def test_following_review_preserves_follower_review(test_db):

    save_review_decision("100", "KEEP", "Keep follower")

    save_following_review_decision(
        "100", "UNFOLLOW_CANDIDATE"
    )

    result = get_review_decision("100")

    assert result["decision"] == "KEEP"
    assert result["notes"] == "Keep follower"


def test_follower_review_preserves_following_review(test_db):

    save_following_review_decision(
        "100", "KEEP", "Keep following"
    )

    save_review_decision("100", "REMOVE_CANDIDATE")

    result = get_following_review_decision("100")

    assert result["decision"] == "KEEP"
    assert result["notes"] == "Keep following"


def test_following_reset_preserves_follower_review(test_db):

    save_review_decision("100", "KEEP")

    save_following_review_decision(
        "100", "UNFOLLOW_CANDIDATE"
    )

    reset_following_review_decision("100")

    assert get_review_decision("100")["decision"] == "KEEP"

    assert (
            get_following_review_decision("100")["decision"]
            == "PENDING"
    )


def test_following_only_account_can_be_reviewed(test_db):

    save_following_review_decision(
        "200", "UNFOLLOW_CANDIDATE"
    )

    assert (
            get_following_review_decision("200")["decision"]
            == "UNFOLLOW_CANDIDATE"
    )


def test_follower_only_account_is_rejected(test_db):

    with pytest.raises(ValueError):
        save_following_review_decision("300", "KEEP")

    assert get_following_review_decisions() == []


def test_remove_candidate_is_rejected(test_db):

    with pytest.raises(ValueError):
        save_following_review_decision(
            "100", "REMOVE_CANDIDATE"
        )

    assert get_following_review_decisions() == []


def test_historical_following_retains_review(test_db):

    save_following_review_decision(
        "400", "KEEP", "Historical connection"
    )

    result = get_following_review_decision("400")

    assert result["decision"] == "KEEP"
    assert result["notes"] == "Historical connection"
