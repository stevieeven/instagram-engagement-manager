
import pytest

from src import database
from src.whitelist import add_to_whitelist, remove_from_whitelist
from src.following_whitelist import (
    set_following_whitelist_status,
    add_to_following_whitelist,
    remove_from_following_whitelist,
    get_following_whitelisted_accounts,
)


@pytest.fixture
def test_db(tmp_path, monkeypatch):

    monkeypatch.setattr(
        database,
        "DB_PATH",
        tmp_path / "test_instagram.db",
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
                    ("100", "zeta", "2026-01-01", "2026-12-01"),
                    ("200", "Alpha", "2026-01-01", "2026-12-01"),
                    ("300", "follower_only", "2026-01-01", "2026-12-01"),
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


def read_status(user_id, direction="following"):

    queries = {
        "following": """
            SELECT is_whitelisted
            FROM following
            WHERE user_id = ?
        """,
        "followers": """
            SELECT is_whitelisted
            FROM followers
            WHERE user_id = ?
        """,
    }

    conn = database.get_connection()

    try:

        return conn.execute(
            queries[direction],
            (user_id,),
        ).fetchone()["is_whitelisted"]

    finally:

        conn.close()


# Existing whitelist tests


def test_add(test_db):

    add_to_following_whitelist("100")

    assert read_status("100") == 1


def test_remove(test_db):

    add_to_following_whitelist("100")
    remove_from_following_whitelist("100")

    assert read_status("100") == 0


def test_add_idempotent(test_db):

    add_to_following_whitelist("100")
    add_to_following_whitelist("100")

    assert read_status("100") == 1
    assert len(get_following_whitelisted_accounts()) == 1


def test_remove_idempotent(test_db):

    remove_from_following_whitelist("100")
    remove_from_following_whitelist("100")

    assert read_status("100") == 0


def test_unknown_account(test_db):

    with pytest.raises(ValueError):
        add_to_following_whitelist("999")


def test_other_accounts_unaffected(test_db):

    add_to_following_whitelist("100")

    assert read_status("200") == 0


def test_get_accounts(test_db):

    add_to_following_whitelist("100")
    add_to_following_whitelist("200")

    accounts = get_following_whitelisted_accounts()

    assert [a["user_id"] for a in accounts] == ["200", "100"]

    assert all(
        a["is_whitelisted"] == 1
        for a in accounts
    )


def test_empty(test_db):

    assert get_following_whitelisted_accounts() == []


def test_invalid_id(test_db):

    with pytest.raises(ValueError):
        add_to_following_whitelist("")


# Restored validation tests


def test_invalid_status(test_db):

    with pytest.raises(TypeError):
        set_following_whitelist_status("100", "yes")

    assert read_status("100") == 0


def test_sql_injection(test_db):

    with pytest.raises(ValueError):
        add_to_following_whitelist("' OR 1=1 --")

    assert read_status("100") == 0
    assert read_status("200") == 0
    assert get_following_whitelisted_accounts() == []


def test_username_change(test_db):

    add_to_following_whitelist("100")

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

    accounts = get_following_whitelisted_accounts()

    assert len(accounts) == 1
    assert accounts[0]["user_id"] == "100"
    assert accounts[0]["username"] == "renamed_account"
    assert accounts[0]["is_whitelisted"] == 1


# Bidirectional relationship isolation tests


def test_following_whitelist_preserves_follower_protection(test_db):

    add_to_following_whitelist("100")

    assert read_status("100", "following") == 1
    assert read_status("100", "followers") == 0

    add_to_whitelist("100")

    remove_from_following_whitelist("100")

    assert read_status("100", "following") == 0
    assert read_status("100", "followers") == 1


def test_follower_whitelist_preserves_following_protection(test_db):

    add_to_whitelist("100")

    assert read_status("100", "followers") == 1
    assert read_status("100", "following") == 0

    add_to_following_whitelist("100")

    remove_from_whitelist("100")

    assert read_status("100", "followers") == 0
    assert read_status("100", "following") == 1


def test_follower_only_account_rejected(test_db):

    with pytest.raises(ValueError):
        add_to_following_whitelist("300")

    assert read_status("300", "followers") == 0
    assert get_following_whitelisted_accounts() == []


def test_following_only_account_protection(test_db):

    add_to_following_whitelist("200")

    assert read_status("200", "following") == 1

    accounts = get_following_whitelisted_accounts()

    assert len(accounts) == 1
    assert accounts[0]["user_id"] == "200"

    remove_from_following_whitelist("200")

    assert read_status("200", "following") == 0


def test_historical_account_protection_retention(test_db):

    add_to_following_whitelist("100")

    conn = database.get_connection()

    try:

        with conn:

            conn.execute(
                """
                UPDATE following
                SET is_current = 0
                WHERE user_id = ?
                """,
                ("100",),
            )

    finally:

        conn.close()

    accounts = get_following_whitelisted_accounts()

    assert len(accounts) == 1
    assert accounts[0]["user_id"] == "100"
    assert accounts[0]["is_current"] == 0
    assert accounts[0]["is_whitelisted"] == 1
