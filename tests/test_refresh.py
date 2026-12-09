from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from src.refresh import run_stage

from src import refresh


@pytest.fixture
def mocked_pipeline(monkeypatch):

    calls = []

    client = SimpleNamespace(user_id=12345)

    def register(name, return_value=None):

        def operation(*args, **kwargs):

            calls.append(name)

            return return_value

        mock = Mock(side_effect=operation)

        monkeypatch.setattr(
            refresh,
            name,
            mock,
        )

        return mock

    mocks = {
        "prerequisites": register(
            "validate_refresh_prerequisites"
        ),

        "authenticate": register(
            "authenticate",
            client,
        ),

        "followers": register(
            "ingest_follower_snapshot",
            787,
        ),

        "media": register(
            "ingest_media",
            3,
        ),

        "post_engagement": register(
            "ingest_post_engagement",
            40,
        ),

        "story_engagement": register(
            "ingest_story_engagement",
            10,
        ),

        "identity_resolution": register(
            "resolve_identities",
            1251,
        ),

        "validation": register(
            "validate_database"
        ),
    }

    return SimpleNamespace(
        calls=calls,
        client=client,
        mocks=mocks,
    )


def test_refresh_execution_order(mocked_pipeline):

    refresh.refresh_audience()

    assert mocked_pipeline.calls == [
        "validate_refresh_prerequisites",
        "authenticate",
        "ingest_follower_snapshot",
        "ingest_media",
        "ingest_post_engagement",
        "ingest_story_engagement",
        "resolve_identities",
        "validate_database",
    ]


def test_authentication_occurs_once(mocked_pipeline):

    refresh.refresh_audience()

    mocked_pipeline.mocks[
        "authenticate"
    ].assert_called_once_with()


def test_default_parameters(mocked_pipeline):

    refresh.refresh_audience()

    client = mocked_pipeline.client
    mocks = mocked_pipeline.mocks

    mocks["followers"].assert_called_once_with(
        client,
        amount=800,
    )

    mocks["media"].assert_called_once_with(
        client,
        source="posts",
        amount=5,
    )

    mocks["post_engagement"].assert_called_once_with(
        client,
        amount=3,
    )

    mocks["story_engagement"].assert_called_once_with(
        client
    )


def test_custom_parameters(mocked_pipeline):

    refresh.refresh_audience(
        followers=100,
        posts=10,
        engagement_posts=5,
    )

    client = mocked_pipeline.client
    mocks = mocked_pipeline.mocks

    mocks["followers"].assert_called_once_with(
        client,
        amount=100,
    )

    mocks["media"].assert_called_once_with(
        client,
        source="posts",
        amount=10,
    )

    mocks["post_engagement"].assert_called_once_with(
        client,
        amount=5,
    )


def test_refresh_summary(mocked_pipeline):

    results = refresh.refresh_audience()

    assert results["followers_retrieved"] == 787

    assert results["posts_retrieved"] == 3

    assert results["post_engagements_retrieved"] == 40

    assert results["story_engagements_retrieved"] == 10

    assert results["identity_mappings"] == 1251

    assert results["duration_seconds"] >= 0


def test_zero_engagement_is_valid(mocked_pipeline):

    mocked_pipeline.mocks[
        "story_engagement"
    ].side_effect = None

    mocked_pipeline.mocks[
        "story_engagement"
    ].return_value = 0

    results = refresh.refresh_audience()

    assert results["story_engagements_retrieved"] == 0

    mocked_pipeline.mocks[
        "validation"
    ].assert_called_once()


@pytest.mark.parametrize(
    "failed_stage",
    [
        "prerequisites",
        "authenticate",
        "followers",
        "media",
        "post_engagement",
        "story_engagement",
        "identity_resolution",
        "validation",
    ],
)
def test_pipeline_stops_on_failure(
        mocked_pipeline,
        failed_stage,
):

    mocks = mocked_pipeline.mocks

    mocks[failed_stage].side_effect = RuntimeError(
        "Simulated pipeline failure"
    )

    with pytest.raises(
            RuntimeError,
            match="Simulated pipeline failure",
    ):

        refresh.refresh_audience()

    failure_reached = False

    for name, mock in mocks.items():

        if failure_reached:

            mock.assert_not_called()

        else:

            mock.assert_called_once()

        if name == failed_stage:

            failure_reached = True


@pytest.mark.parametrize(
    "parameters",
    [
        {"followers": 0},
        {"followers": -1},
        {"followers": True},
        {"followers": "800"},
        {"followers": 1.5},
        {"posts": 0},
        {"posts": -5},
        {"engagement_posts": 0},
        {"engagement_posts": -3},
    ],
)
def test_invalid_parameters(
        mocked_pipeline,
        parameters,
):

    with pytest.raises(ValueError):

        refresh.refresh_audience(**parameters)

    assert mocked_pipeline.calls == []

    for mock in mocked_pipeline.mocks.values():

        mock.assert_not_called()


def test_run_stage_returns_operation_result():

    operation = Mock(return_value=42)

    result = refresh.run_stage(
        "Example stage",
        operation,
    )

    assert result == 42

    operation.assert_called_once_with()


def test_run_stage_propagates_exception():

    operation = Mock(
        side_effect=RuntimeError("Stage failure")
    )

    with pytest.raises(
            RuntimeError,
            match="Stage failure",
    ):

        refresh.run_stage(
            "Example stage",
            operation,
        )

def test_run_stage_reports_successful_progress():

    events = []

    def callback(name, status, elapsed):
        events.append((name, status, elapsed))

    result = run_stage(
        "Test stage",
        lambda: 42,
        progress_callback=callback,
    )

    assert result == 42

    assert len(events) == 2

    assert events[0] == (
        "Test stage",
        "RUNNING",
        0.0,
    )

    assert events[1][0] == "Test stage"
    assert events[1][1] == "SUCCESS"
    assert events[1][2] >= 0

def test_run_stage_reports_failed_progress():

    events = []

    def callback(name, status, elapsed):
        events.append((name, status, elapsed))

    def failing_operation():
        raise RuntimeError("Simulated failure")

    with pytest.raises(
            RuntimeError,
            match="Simulated failure",
    ):

        run_stage(
            "Test stage",
            failing_operation,
            progress_callback=callback,
        )

    assert len(events) == 2

    assert events[0][1] == "RUNNING"
    assert events[1][1] == "FAILED"
    assert events[1][2] >= 0

def test_refresh_uses_custom_authentication_provider(
        mocked_pipeline,
        monkeypatch,
):

    from types import SimpleNamespace
    from unittest.mock import Mock
    import src.refresh as refresh

    default_authentication = Mock()

    monkeypatch.setattr(
        refresh,
        "authenticate",
        default_authentication,
    )

    custom_authentication = Mock(
        return_value=SimpleNamespace(
            user_id=12345
        )
    )

    refresh.refresh_audience(
        authentication_provider=custom_authentication,
    )

    custom_authentication.assert_called_once_with()

    default_authentication.assert_not_called()

def test_refresh_reports_all_pipeline_stages(
        mocked_pipeline,
):

    import src.refresh as refresh

    events = []

    def callback(name, status, elapsed):
        events.append((name, status, elapsed))

    refresh.refresh_audience(
        progress_callback=callback,
    )

    expected_stages = [
        "Prerequisite validation",
        "Authentication",
        "Follower snapshot",
        "Media ingestion",
        "Post engagement",
        "Story engagement",
        "Identity resolution",
        "Database validation",
    ]

    running_stages = [
        name
        for name, status, elapsed in events
        if status == "RUNNING"
    ]

    successful_stages = [
        name
        for name, status, elapsed in events
        if status == "SUCCESS"
    ]

    assert running_stages == expected_stages

    assert successful_stages == expected_stages

    assert len(events) == 16

    assert all(
        status != "FAILED"
        for name, status, elapsed in events
    )