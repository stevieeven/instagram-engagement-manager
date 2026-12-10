import pandas as pd
import pytest
from src.following_management import (
    get_following_directory, calculate_following_metrics, filter_following_directory,
)


@pytest.fixture
def audience():
    return pd.DataFrame([
        ('Zebra', 1, 1, 'OBSERVED', 'OBSERVED', 1),
        ('alpha', 0, 1, 'UNKNOWN', 'OBSERVED', 0),
        ('Beta', 0, 1, 'UNVERIFIED', 'OBSERVED', 0),
        ('dot.name', 0, 1, 'CONFIRMED_ABSENT', 'OBSERVED', 0),
        ('historical', 0, 0, 'UNKNOWN', 'UNVERIFIED', 1),
        ('follower', 1, 0, 'OBSERVED', 'UNKNOWN', None),
    ], columns=['username', 'in_latest_follower_snapshot', 'in_latest_following_snapshot',
                'follower_membership_status', 'following_membership_status', 'is_following_whitelisted'])


def test_directory(audience):
    assert get_following_directory(audience).username.tolist() == ['alpha', 'Beta', 'dot.name', 'Zebra']


def test_metrics(audience):
    assert calculate_following_metrics(audience) == {
        'observed_following': 4, 'observed_mutual': 1, 'following_only_observed': 3,
        'confirmed_non_mutual': 1, 'unverified_follower_membership': 1,
        'unknown_follower_membership': 1, 'whitelisted': 1, 'unverified_following': 1,
    }


@pytest.mark.parametrize('relationship, expected', [
    ('ALL', ['alpha', 'Beta', 'dot.name', 'Zebra']),
    ('MUTUAL_OBSERVED', ['Zebra']),
    ('FOLLOWING_ONLY_OBSERVED', ['alpha', 'Beta', 'dot.name']),
    ('CONFIRMED_NON_MUTUAL', ['dot.name']),
    ('UNVERIFIED', ['Beta']),
    ('UNKNOWN', ['alpha']),
])
def test_relationship_filters(audience, relationship, expected):
    assert filter_following_directory(get_following_directory(audience), relationship).username.tolist() == expected


def test_literal_search(audience):
    assert filter_following_directory(get_following_directory(audience), search='.').username.tolist() == ['dot.name']


def test_case_insensitive_search(audience):
    assert filter_following_directory(get_following_directory(audience), search=' ALPHA ').username.tolist() == ['alpha']


def test_whitelist(audience):
    assert filter_following_directory(get_following_directory(audience), whitelisted_only=True).username.tolist() == ['Zebra']


def test_combined_filters(audience):
    assert filter_following_directory(get_following_directory(audience), 'FOLLOWING_ONLY_OBSERVED', whitelisted_only=True).empty


def test_invalid_filter(audience):
    with pytest.raises(ValueError):
        filter_following_directory(get_following_directory(audience), 'INVALID')


def test_empty(audience):
    empty = audience.iloc[:0]
    assert all(value == 0 for value in calculate_following_metrics(empty).values())
    assert filter_following_directory(get_following_directory(empty)).empty


def test_no_mutation(audience):
    original = audience.copy(deep=True)
    directory = get_following_directory(audience)
    filtered = filter_following_directory(directory)
    filtered.loc[:, 'username'] = 'changed'
    pd.testing.assert_frame_equal(audience, original)
    assert 'changed' not in directory.username.tolist()
