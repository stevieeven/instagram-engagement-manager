
import json

import pytest

from src.export_parser import (
    parse_followers,
    parse_following,
    normalize_username,
    normalize_timestamp
)


def write_json(tmp_path, filename, payload):

    path = tmp_path / filename

    path.write_text(
        json.dumps(payload),
        encoding="utf-8"
    )

    return path


def test_parse_followers(tmp_path):

    payload = [
        {
            "title": "",
            "media_list_data": [],
            "string_list_data": [
                {
                    "href": "https://www.instagram.com/test_user/",
                    "value": "Test_User",
                    "timestamp": 1760000000
                }
            ]
        }
    ]

    path = write_json(
        tmp_path,
        "followers_1.json",
        payload
    )

    records = parse_followers(path)

    assert len(records) == 1

    record = records[0]

    assert record.username == "test_user"
    assert record.relationship_type == "follower"
    assert record.source_file == "followers_1.json"
    assert record.relationship_at == normalize_timestamp(
        1760000000
    )


def test_parse_following(tmp_path):

    payload = {
        "relationships_following": [
            {
                "title": "Test_User",
                "string_list_data": [
                    {
                        "href": "https://www.instagram.com/test_user/",
                        "timestamp": 1760000000
                    }
                ]
            }
        ]
    }

    path = write_json(
        tmp_path,
        "following.json",
        payload
    )

    records = parse_following(path)

    assert len(records) == 1

    record = records[0]

    assert record.username == "test_user"
    assert record.relationship_type == "following"
    assert record.source_file == "following.json"


def test_normalize_username():

    assert normalize_username(
        "  Test_User  "
    ) == "test_user"


def test_empty_username_rejected():

    with pytest.raises(ValueError):
        normalize_username("   ")


def test_normalize_timestamp():

    assert normalize_timestamp(0) == (
        "1970-01-01T00:00:00+00:00"
    )


def test_invalid_followers_schema(tmp_path):

    path = write_json(
        tmp_path,
        "followers_1.json",
        {"unexpected": []}
    )

    with pytest.raises(ValueError):
        parse_followers(path)


def test_invalid_follower_entry_count(tmp_path):

    payload = [
        {
            "title": "",
            "string_list_data": []
        }
    ]

    path = write_json(
        tmp_path,
        "followers_1.json",
        payload
    )

    with pytest.raises(ValueError):
        parse_followers(path)


def test_empty_followers_export(tmp_path):

    path = write_json(
        tmp_path,
        "followers_1.json",
        []
    )

    assert parse_followers(path) == []


def test_empty_following_export(tmp_path):

    path = write_json(
        tmp_path,
        "following.json",
        {"relationships_following": []}
    )

    assert parse_following(path) == []
