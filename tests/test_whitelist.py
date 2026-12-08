import pytest

from src import database

from src.whitelist import (
    set_whitelist_status,
    add_to_whitelist,
    remove_from_whitelist,
    get_whitelisted_accounts,
)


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


def read_whitelist_status(user_id):

    conn = database.get_connection()

    try:

        row = conn.execute(
            """
            SELECT is_whitelisted
            FROM followers
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        return row["is_whitelisted"]

    finally:

        conn.close()


def test_add_to_whitelist(test_db):

    add_to_whitelist("100")

    assert read_whitelist_status("100") == 1


def test_remove_from_whitelist(test_db):

    add_to_whitelist("100")
    remove_from_whitelist("100")

    assert read_whitelist_status("100") == 0


def test_add_is_idempotent(test_db):

    add_to_whitelist("100")
    add_to_whitelist("100")

    assert read_whitelist_status("100") == 1

    assert len(get_whitelisted_accounts()) == 1


def test_remove_is_idempotent(test_db):

    remove_from_whitelist("100")
    remove_from_whitelist("100")

    assert read_whitelist_status("100") == 0


def test_unknown_follower_is_rejected(test_db):

    with pytest.raises(ValueError):

        add_to_whitelist("999")


def test_other_followers_are_unaffected(test_db):

    add_to_whitelist("100")

    assert read_whitelist_status("100") == 1
    assert read_whitelist_status("200") == 0


def test_get_whitelisted_accounts(test_db):

    add_to_whitelist("100")
    add_to_whitelist("200")

    accounts = get_whitelisted_accounts()

    assert len(accounts) == 2

    assert {
               account["user_id"]
               for account in accounts
           } == {"100", "200"}


def test_empty_whitelist(test_db):

    assert get_whitelisted_accounts() == []


def test_invalid_user_id(test_db):

    with pytest.raises(ValueError):

        add_to_whitelist("")


def test_invalid_whitelist_status(test_db):

    with pytest.raises(TypeError):

        set_whitelist_status("100", "yes")

    assert read_whitelist_status("100") == 0


def test_sql_injection_is_rejected(test_db):

    with pytest.raises(ValueError):

        add_to_whitelist("' OR 1=1 --")

    assert read_whitelist_status("100") == 0
    assert read_whitelist_status("200") == 0


def test_whitelist_survives_username_change(test_db):

    add_to_whitelist("100")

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

    accounts = get_whitelisted_accounts()

    assert len(accounts) == 1
    assert accounts[0]["username"] == "renamed_account"
    assert accounts[0]["user_id"] == "100"
    assert accounts[0]["is_whitelisted"] == 1