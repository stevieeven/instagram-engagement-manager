from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src import database
from src.ingestion import ingest_following_snapshot


@pytest.fixture
def conn(tmp_path, monkeypatch):

    monkeypatch.setattr(
        database,
        "DB_PATH",
        tmp_path / "test_instagram.db",
        )

    database.initialize_database()

    connection = database.get_connection()

    try:
        yield connection

    finally:
        connection.close()


@pytest.fixture
def client():

    client = Mock()

    client.user_id = 999

    client.user_info.return_value = SimpleNamespace(
        following_count=3
    )

    client.user_following.return_value = {
        100: SimpleNamespace(username="account_a"),
        200: SimpleNamespace(username="account_b"),
    }

    return client


def test_successful_following_ingestion(conn, client):

    count = ingest_following_snapshot(
        client,
        amount=2,
    )

    assert count == 2

    client.user_info.assert_called_once_with(999)

    client.user_following.assert_called_once_with(
        999,
        amount=2,
    )


def test_following_relationships_persisted(conn, client):

    ingest_following_snapshot(client, amount=2)

    rows = conn.execute(
        """
        SELECT user_id
        FROM following
        """
    ).fetchall()

    assert {row[0] for row in rows} == {
        "100",
        "200",
    }


def test_snapshot_metadata(conn, client):

    ingest_following_snapshot(client, amount=2)

    snapshot = conn.execute(
        "SELECT * FROM following_snapshots"
    ).fetchone()

    assert snapshot["expected_count"] == 3
    assert snapshot["retrieved_count"] == 2
    assert snapshot["status"] == "PARTIAL"
    assert snapshot["is_complete"] == 0


def test_snapshot_membership(conn, client):

    ingest_following_snapshot(client, amount=2)

    count = conn.execute(
        """
        SELECT COUNT(*)
        FROM following_snapshot_members
        """
    ).fetchone()[0]

    assert count == 2


def test_successful_ingestion_audit(conn, client):

    ingest_following_snapshot(client, amount=2)

    run = conn.execute(
        """
        SELECT *
        FROM ingestion_runs
        """
    ).fetchone()

    assert run["source"] == "following_snapshot"
    assert run["status"] == "SUCCESS"
    assert run["records_retrieved"] == 2
    assert run["completed_at"] is not None


def test_extraction_failure(conn, client):

    client.user_following.side_effect = RuntimeError(
        "Simulated extraction failure"
    )

    with pytest.raises(RuntimeError):

        ingest_following_snapshot(client, amount=2)

    run = conn.execute(
        "SELECT * FROM ingestion_runs"
    ).fetchone()

    assert run["status"] == "FAILED"
    assert run["error_message"] is not None

    count = conn.execute(
        "SELECT COUNT(*) FROM following_snapshots"
    ).fetchone()[0]

    assert count == 0


def test_persistence_failure_rolls_back(
        conn,
        client,
        monkeypatch,
):

    from src import ingestion

    original = ingestion.persist_following_snapshot

    def failing_persistence(*args, **kwargs):

        original(*args, **kwargs)

        raise RuntimeError(
            "Simulated persistence failure"
        )

    monkeypatch.setattr(
        ingestion,
        "persist_following_snapshot",
        failing_persistence,
    )

    with pytest.raises(RuntimeError):

        ingest_following_snapshot(client, amount=2)

    for table in (
            "users",
            "following",
            "following_snapshots",
            "following_snapshot_members",
    ):

        count = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

        assert count == 0

    run = conn.execute(
        "SELECT * FROM ingestion_runs"
    ).fetchone()

    assert run["status"] == "FAILED"


def test_matching_counts_remain_partial(conn, client):

    client.user_info.return_value.following_count = 2

    ingest_following_snapshot(client, amount=2)

    snapshot = conn.execute(
        "SELECT * FROM following_snapshots"
    ).fetchone()

    assert snapshot["status"] == "PARTIAL"
    assert snapshot["is_complete"] == 0


def test_empty_extraction(conn, client):

    client.user_following.return_value = {}

    count = ingest_following_snapshot(
        client,
        amount=2,
    )

    assert count == 0

    snapshot = conn.execute(
        "SELECT * FROM following_snapshots"
    ).fetchone()

    assert snapshot["retrieved_count"] == 0
    assert snapshot["is_complete"] == 0


@pytest.mark.parametrize(
    "amount",
    [0, -1, True, 1.5],
)
def test_invalid_amount(conn, client, amount):

    with pytest.raises(ValueError):

        ingest_following_snapshot(
            client,
            amount=amount,
        )

    client.user_following.assert_not_called()


def test_repeated_ingestion(conn, client):

    ingest_following_snapshot(client, amount=2)

    ingest_following_snapshot(client, amount=2)

    expected_counts = {
        "users": 2,
        "following": 2,
        "following_snapshots": 2,
        "following_snapshot_members": 4,
        "ingestion_runs": 2,
    }

    for table, expected in expected_counts.items():

        actual = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

        assert actual == expected