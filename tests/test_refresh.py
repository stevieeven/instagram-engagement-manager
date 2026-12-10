import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from src import refresh
from src.refresh import run_stage


@pytest.fixture
def mocked_pipeline(monkeypatch):
    calls = []
    client = SimpleNamespace(user_id=12345)

    def register(name, return_value=None):
        def operation(*args, **kwargs):
            calls.append(name)
            return return_value
        mock = Mock(side_effect=operation)
        monkeypatch.setattr(refresh, name, mock)
        return mock

    mocks = {
        "prerequisites": register("validate_refresh_prerequisites"),
        "authenticate": register("authenticate", client),
        "followers": register("ingest_follower_snapshot", 787),
        "following": register("ingest_following_snapshot", 915),
        "media": register("ingest_media", 3),
        "post_engagement": register("ingest_post_engagement", 40),
        "story_engagement": register("ingest_story_engagement", 10),
        "identity_resolution": register("resolve_identities", 1251),
        "validation": register("validate_database"),
    }
    return SimpleNamespace(calls=calls, client=client, mocks=mocks)


def test_refresh_execution_order(mocked_pipeline):
    refresh.refresh_audience()
    assert mocked_pipeline.calls == [
        "validate_refresh_prerequisites", "authenticate",
        "ingest_follower_snapshot", "ingest_following_snapshot",
        "ingest_media", "ingest_post_engagement", "ingest_story_engagement",
        "resolve_identities", "validate_database",
    ]


def test_authentication_occurs_once(mocked_pipeline):
    refresh.refresh_audience()
    mocked_pipeline.mocks["authenticate"].assert_called_once_with()


def test_default_parameters(mocked_pipeline):
    refresh.refresh_audience()
    client, mocks = mocked_pipeline.client, mocked_pipeline.mocks
    mocks["followers"].assert_called_once_with(client, amount=800)
    mocks["following"].assert_called_once_with(client, amount=1000)
    mocks["media"].assert_called_once_with(client, source="posts", amount=5)
    mocks["post_engagement"].assert_called_once_with(client, amount=3)
    mocks["story_engagement"].assert_called_once_with(client)


def test_custom_parameters(mocked_pipeline):
    refresh.refresh_audience(followers=100, following=200, posts=10, engagement_posts=5)
    client, mocks = mocked_pipeline.client, mocked_pipeline.mocks
    mocks["followers"].assert_called_once_with(client, amount=100)
    mocks["following"].assert_called_once_with(client, amount=200)
    mocks["media"].assert_called_once_with(client, source="posts", amount=10)
    mocks["post_engagement"].assert_called_once_with(client, amount=5)


def test_refresh_summary(mocked_pipeline):
    results = refresh.refresh_audience()
    assert results["followers_retrieved"] == 787
    assert results["following_retrieved"] == 915
    assert results["posts_retrieved"] == 3
    assert results["post_engagements_retrieved"] == 40
    assert results["story_engagements_retrieved"] == 10
    assert results["identity_mappings"] == 1251
    assert results["duration_seconds"] >= 0


def test_zero_engagement_is_valid(mocked_pipeline):
    mock = mocked_pipeline.mocks["story_engagement"]
    mock.side_effect = None
    mock.return_value = 0
    assert refresh.refresh_audience()["story_engagements_retrieved"] == 0
    mocked_pipeline.mocks["validation"].assert_called_once()


@pytest.mark.parametrize("failed_stage", [
    "prerequisites", "authenticate", "followers", "following", "media",
    "post_engagement", "story_engagement", "identity_resolution", "validation",
])
def test_pipeline_stops_on_failure(mocked_pipeline, failed_stage):
    mocks = mocked_pipeline.mocks
    mocks[failed_stage].side_effect = RuntimeError("Simulated pipeline failure")
    with pytest.raises(RuntimeError, match="Simulated pipeline failure"):
        refresh.refresh_audience()
    failure_reached = False
    for name, mock in mocks.items():
        if failure_reached:
            mock.assert_not_called()
        else:
            mock.assert_called_once()
        if name == failed_stage:
            failure_reached = True


@pytest.mark.parametrize("parameters", [
    {"followers": 0}, {"followers": -1}, {"followers": True},
    {"followers": "800"}, {"followers": 1.5}, {"posts": 0}, {"posts": -5},
    {"engagement_posts": 0}, {"engagement_posts": -3},
    {"following": 0}, {"following": -1}, {"following": True},
    {"following": "1000"}, {"following": 1.5},
])
def test_invalid_parameters(mocked_pipeline, parameters):
    with pytest.raises(ValueError):
        refresh.refresh_audience(**parameters)
    assert mocked_pipeline.calls == []
    for mock in mocked_pipeline.mocks.values():
        mock.assert_not_called()


def test_run_stage_returns_operation_result():
    operation = Mock(return_value=42)
    assert run_stage("Example stage", operation) == 42
    operation.assert_called_once_with()


def test_run_stage_propagates_exception():
    operation = Mock(side_effect=RuntimeError("Stage failure"))
    with pytest.raises(RuntimeError, match="Stage failure"):
        run_stage("Example stage", operation)


def test_run_stage_reports_successful_progress():
    events = []
    assert run_stage("Test stage", lambda: 42, lambda *args: events.append(args)) == 42
    assert len(events) == 2
    assert events[0] == ("Test stage", "RUNNING", 0.0)
    assert events[1][:2] == ("Test stage", "SUCCESS")
    assert events[1][2] >= 0


def test_run_stage_reports_failed_progress():
    events = []
    operation = Mock(side_effect=RuntimeError("Simulated failure"))
    with pytest.raises(RuntimeError, match="Simulated failure"):
        run_stage("Test stage", operation, lambda *args: events.append(args))
    assert len(events) == 2
    assert events[0][1] == "RUNNING"
    assert events[1][1] == "FAILED"
    assert events[1][2] >= 0


def test_refresh_uses_custom_authentication_provider(mocked_pipeline, monkeypatch):
    default_authentication = Mock()
    monkeypatch.setattr(refresh, "authenticate", default_authentication)
    custom_authentication = Mock(return_value=SimpleNamespace(user_id=12345))
    refresh.refresh_audience(authentication_provider=custom_authentication)
    custom_authentication.assert_called_once_with()
    default_authentication.assert_not_called()
    mocked_pipeline.mocks["following"].assert_called_once_with(
        custom_authentication.return_value, amount=1000
    )


def test_refresh_reports_all_pipeline_stages(mocked_pipeline):
    events = []
    refresh.refresh_audience(progress_callback=lambda *args: events.append(args))
    expected_stages = [
        "Prerequisite validation", "Authentication", "Follower snapshot",
        "Following snapshot", "Media ingestion", "Post engagement",
        "Story engagement", "Identity resolution", "Database validation",
    ]
    assert [n for n, s, _ in events if s == "RUNNING"] == expected_stages
    assert [n for n, s, _ in events if s == "SUCCESS"] == expected_stages
    assert len(events) == 18
    assert all(s != "FAILED" for _, s, _ in events)


def test_positional_arguments_remain_compatible(mocked_pipeline):
    refresh.refresh_audience(100, 10, 5)
    mocked_pipeline.mocks["followers"].assert_called_once_with(mocked_pipeline.client, amount=100)
    mocked_pipeline.mocks["following"].assert_called_once_with(mocked_pipeline.client, amount=1000)
    mocked_pipeline.mocks["media"].assert_called_once_with(mocked_pipeline.client, source="posts", amount=10)
    mocked_pipeline.mocks["post_engagement"].assert_called_once_with(mocked_pipeline.client, amount=5)


def test_following_failure_reports_progress(mocked_pipeline):
    events = []
    mocked_pipeline.mocks["following"].side_effect = RuntimeError("Following failed")
    with pytest.raises(RuntimeError, match="Following failed"):
        refresh.refresh_audience(progress_callback=lambda *args: events.append(args))
    assert events[-1][:2] == ("Following snapshot", "FAILED")
    assert not any(n == "Media ingestion" for n, _, _ in events)


@pytest.fixture
def snapshot_database(tmp_path, monkeypatch):
    path = tmp_path / "snapshots.db"
    with sqlite3.connect(path) as conn:
        for direction in ("follower", "following"):
            conn.executescript(f"""
                CREATE TABLE {direction}_snapshots (
                    snapshot_id INTEGER PRIMARY KEY, status TEXT, retrieved_count INTEGER
                );
                CREATE TABLE {direction}_snapshot_members (
                    snapshot_id INTEGER REFERENCES {direction}_snapshots(snapshot_id), user_id TEXT
                );
                INSERT INTO {direction}_snapshots VALUES (1, 'PARTIAL', 1);
                INSERT INTO {direction}_snapshot_members VALUES (1, '123');
            """)
    monkeypatch.setattr(refresh, "get_connection", lambda: sqlite3.connect(path))
    return path


def test_database_validation_reconciles_both_directions(snapshot_database):
    refresh.validate_database()


@pytest.mark.parametrize("direction", ["follower", "following"])
def test_database_validation_rejects_snapshot_mismatch(snapshot_database, direction):
    with sqlite3.connect(snapshot_database) as conn:
        conn.execute(f"UPDATE {direction}_snapshots SET retrieved_count = 2")
    with pytest.raises(RuntimeError, match=f"{direction.capitalize()} snapshot reconciliation failed"):
        refresh.validate_database()


def test_database_validation_ignores_failed_snapshots(snapshot_database):
    with sqlite3.connect(snapshot_database) as conn:
        conn.execute("INSERT INTO following_snapshots VALUES (2, 'FAILED', 5)")
    refresh.validate_database()
