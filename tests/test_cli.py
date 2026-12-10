import sys

from unittest.mock import Mock

import pytest

import main as cli


@pytest.fixture
def mocked_cli(monkeypatch):

    initialize = Mock()

    authenticate = Mock()

    authenticate.return_value.user_id = 999

    following = Mock(return_value=20)

    refresh = Mock()

    inspect = Mock()

    followers = Mock(return_value=20)

    monkeypatch.setattr(
        cli, "initialize_database", initialize
    )

    monkeypatch.setattr(
        cli, "authenticate", authenticate
    )

    monkeypatch.setattr(
        cli, "ingest_following_snapshot", following
    )

    monkeypatch.setattr(
        cli, "refresh_audience", refresh
    )

    monkeypatch.setattr(
        cli, "inspect_db", inspect
    )

    monkeypatch.setattr(
        cli, "ingest_followers", followers
    )

    return {
        "initialize": initialize,
        "authenticate": authenticate,
        "following": following,
        "refresh": refresh,
        "inspect": inspect,
        "followers": followers,
    }


def test_following_default_amount(monkeypatch):

    monkeypatch.setattr(
        sys,
        "argv",
        ["main.py", "following-snapshot"],
    )

    args = cli.parse_args()

    assert args.following == 20


def test_following_explicit_amount(monkeypatch):

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "following-snapshot",
            "--following",
            "100",
        ],
    )

    args = cli.parse_args()

    assert args.following == 100


def test_standard_defaults(monkeypatch):

    monkeypatch.setattr(
        sys,
        "argv",
        ["main.py", "followers"],
    )

    args = cli.parse_args()

    assert args.followers == 20
    assert args.posts == 5
    assert args.engagement_posts == 1


def test_refresh_defaults(monkeypatch):

    monkeypatch.setattr(
        sys,
        "argv",
        ["main.py", "refresh"],
    )

    args = cli.parse_args()

    assert args.followers == 800
    assert args.following == 1000
    assert args.posts == 5
    assert args.engagement_posts == 3

def test_following_dispatch(
        monkeypatch,
        mocked_cli,
):

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "following-snapshot",
            "--following",
            "20",
        ],
    )

    cli.main()

    mocked_cli["authenticate"].assert_called_once()

    mocked_cli["following"].assert_called_once_with(
        mocked_cli["authenticate"].return_value,
        amount=20,
    )


def test_follower_dispatch(
        monkeypatch,
        mocked_cli,
):

    monkeypatch.setattr(
        sys,
        "argv",
        ["main.py", "followers"],
    )

    cli.main()

    mocked_cli["authenticate"].assert_called_once()

    mocked_cli["followers"].assert_called_once_with(
        mocked_cli["authenticate"].return_value,
        amount=20,
    )


def test_inspect_does_not_authenticate(
        monkeypatch,
        mocked_cli,
):

    monkeypatch.setattr(
        sys,
        "argv",
        ["main.py", "inspect"],
    )

    cli.main()

    mocked_cli["inspect"].assert_called_once()

    mocked_cli["authenticate"].assert_not_called()


def test_refresh_owns_authentication(
        monkeypatch,
        mocked_cli,
):

    monkeypatch.setattr(
        sys,
        "argv",
        ["main.py", "refresh"],
    )

    cli.main()

    mocked_cli["initialize"].assert_called_once()

    mocked_cli["refresh"].assert_called_once_with(
        followers=800,
        following=1000,
        posts=5,
        engagement_posts=3,
    )

    mocked_cli["authenticate"].assert_not_called()

    mocked_cli["followers"].assert_not_called()

    mocked_cli["following"].assert_not_called()


@pytest.mark.parametrize("amount", ["0", "-1"])
def test_invalid_following_argument(
        monkeypatch,
        amount,
):

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "following-snapshot",
            "--following",
            amount,
        ],
    )

def test_refresh_custom_arguments(monkeypatch):

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "refresh",
            "--followers", "500",
            "--following", "1200",
            "--posts", "10",
            "--engagement-posts", "5",
        ],
    )

    args = cli.parse_args()

    assert args.followers == 500
    assert args.following == 1200
    assert args.posts == 10
    assert args.engagement_posts == 5

def test_refresh_custom_dispatch(
            monkeypatch,
            mocked_cli,
    ):

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "refresh",
            "--followers", "500",
            "--following", "1200",
            "--posts", "10",
            "--engagement-posts", "5",
        ],
    )

    cli.main()

    mocked_cli["refresh"].assert_called_once_with(
        followers=500,
        following=1200,
        posts=10,
        engagement_posts=5,
    )

    mocked_cli["initialize"].assert_called_once()

    mocked_cli["authenticate"].assert_not_called()

    mocked_cli["followers"].assert_not_called()

    mocked_cli["following"].assert_not_called()

@pytest.mark.parametrize("amount", ["0", "-1"])
def test_invalid_refresh_following_argument(
        monkeypatch,
        mocked_cli,
        amount,
):

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "refresh",
            "--following",
            amount,
        ],
    )

    with pytest.raises(SystemExit):

        cli.main()

    for mock in mocked_cli.values():

        mock.assert_not_called()

    with pytest.raises(SystemExit):

        cli.parse_args()