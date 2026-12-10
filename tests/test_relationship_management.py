import pandas as pd
import pytest

from src.relationship_management import (
    get_removal_candidates,
    get_eligible_candidates,
    calculate_relationship_metrics,
)


def make_account(**overrides):

    account = {
        "user_id": "100",
        "username": "test_account",
        "is_follower": 1,
        "is_mutual": 0,
        "is_whitelisted": 0,
        "identity_status": "MATCHED",
        "in_latest_snapshot": 1,
        "curation_status": "REVIEW_CANDIDATE",
        "review_decision": "REMOVE_CANDIDATE",
    }

    account.update(overrides)

    return account


def test_removal_candidate_included():

    df = pd.DataFrame([make_account()])

    assert len(get_removal_candidates(df)) == 1


@pytest.mark.parametrize(
    "decision",
    ["PENDING", "KEEP", "DEFERRED"],
)
def test_other_decisions_excluded(decision):

    df = pd.DataFrame([
        make_account(review_decision=decision)
    ])

    assert get_removal_candidates(df).empty


def test_non_follower_excluded():

    df = pd.DataFrame([
        make_account(is_follower=0)
    ])

    assert get_removal_candidates(df).empty


def test_eligible_candidate():

    df = pd.DataFrame([make_account()])

    assert len(get_eligible_candidates(df)) == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"curation_status": "ENGAGED"},
        {"curation_status": "PROTECTED"},
        {"curation_status": "UNKNOWN"},
        {"is_whitelisted": 1},
        {"is_mutual": 1},
        {"is_mutual": None},
        {"identity_status": "UNMATCHED"},
        {"identity_status": "AMBIGUOUS"},
        {"in_latest_snapshot": 0},
        {"user_id": None},
        {"review_decision": "KEEP"},
        {"is_follower": 0},
    ],
)
def test_ineligible_candidate(overrides):

    df = pd.DataFrame([
        make_account(**overrides)
    ])

    assert get_eligible_candidates(df).empty


def test_blocked_candidate_retains_decision():

    df = pd.DataFrame([
        make_account(
            is_whitelisted=1,
            curation_status="PROTECTED",
        )
    ])

    candidates = get_removal_candidates(df)

    assert len(candidates) == 1

    assert get_eligible_candidates(
        candidates
    ).empty


def test_relationship_metrics():

    df = pd.DataFrame([
        make_account(user_id="100"),

        make_account(
            user_id="200",
            is_whitelisted=1,
            curation_status="PROTECTED",
        ),

        make_account(
            user_id="300",
            review_decision="KEEP",
        ),
    ])

    metrics = calculate_relationship_metrics(df)

    assert metrics == {
        "removal_candidates": 2,
        "eligible_candidates": 1,
        "blocked_candidates": 1,
    }


def test_empty_audience():

    df = pd.DataFrame(
        columns=list(make_account().keys())
    )

    assert calculate_relationship_metrics(df) == {
        "removal_candidates": 0,
        "eligible_candidates": 0,
        "blocked_candidates": 0,
    }