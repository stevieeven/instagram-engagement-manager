
import pandas as pd
import pytest

from src.trimming_policy import TrimmingPolicy

from src.trimming_batch import (
    rank_trim_candidates,
    exclude_candidates,
    select_trimming_batch,
    calculate_batch_metrics,
)


@pytest.fixture
def evaluated():

    return pd.DataFrame([
        {
            "user_id": "100",
            "username": "account_a",
            "observed_engagements": 0,
            "follower_since": "2022-01-01",
            "trim_status": "CANDIDATE",
            "requires_reciprocal_verification": True,
        },
        {
            "user_id": "200",
            "username": "account_b",
            "observed_engagements": 0,
            "follower_since": "2020-01-01",
            "trim_status": "CANDIDATE",
            "requires_reciprocal_verification": False,
        },
        {
            "user_id": "300",
            "username": "account_c",
            "observed_engagements": 1,
            "follower_since": "2018-01-01",
            "trim_status": "CANDIDATE",
            "requires_reciprocal_verification": True,
        },
        {
            "user_id": "400",
            "username": "account_d",
            "observed_engagements": 0,
            "follower_since": "2020-01-01",
            "trim_status": "CANDIDATE",
            "requires_reciprocal_verification": True,
        },
        {
            "user_id": "500",
            "username": "account_e",
            "observed_engagements": 0,
            "follower_since": "2015-01-01",
            "trim_status": "PROTECTED",
            "requires_reciprocal_verification": False,
        },
        {
            "user_id": "600",
            "username": "account_f",
            "observed_engagements": 5,
            "follower_since": "2019-01-01",
            "trim_status": "RETAINED",
            "requires_reciprocal_verification": False,
        },
    ])


@pytest.fixture
def ranked(evaluated):

    return rank_trim_candidates(evaluated)


def test_only_candidates_ranked(ranked):

    assert len(ranked) == 4

    assert set(ranked["trim_status"]) == {
        "CANDIDATE"
    }


def test_ranking_order(ranked):

    assert ranked["user_id"].tolist() == [
        "200", "400", "100", "300"
    ]


def test_sequential_candidate_ranks(ranked):

    assert ranked["candidate_rank"].tolist() == [
        1, 2, 3, 4
    ]


def test_deterministic_ranking(evaluated):

    shuffled = evaluated.sample(
        frac=1,
        random_state=42,
    )

    first = rank_trim_candidates(evaluated)
    second = rank_trim_candidates(shuffled)

    pd.testing.assert_frame_equal(first, second)


def test_ranking_does_not_modify_input(evaluated):

    original = evaluated.copy(deep=True)

    rank_trim_candidates(evaluated)

    pd.testing.assert_frame_equal(
        evaluated,
        original,
    )


def test_missing_relationship_date_ranked_last(
        evaluated,
):

    evaluated.loc[
        evaluated["user_id"] == "200",
        "follower_since",
    ] = None

    ranked = rank_trim_candidates(evaluated)

    assert ranked["user_id"].tolist() == [
        "400", "100", "200", "300"
    ]


def test_duplicate_candidate_ids_rejected(
        evaluated,
):

    duplicate = evaluated.iloc[[0]]

    audience = pd.concat(
        [evaluated, duplicate],
        ignore_index=True,
    )

    with pytest.raises(ValueError):

        rank_trim_candidates(audience)


@pytest.mark.parametrize(
    "user_id",
    [None, "", "   "],
)
def test_invalid_candidate_id(
        evaluated, user_id
):

    evaluated.loc[0, "user_id"] = user_id

    with pytest.raises(ValueError):

        rank_trim_candidates(evaluated)


def test_exclude_candidate(ranked):

    result = exclude_candidates(
        ranked,
        excluded_user_ids={"200"},
    )

    assert result["user_id"].tolist() == [
        "400", "100", "300"
    ]


def test_exclude_multiple_candidates(ranked):

    result = exclude_candidates(
        ranked,
        excluded_user_ids={"200", "400"},
    )

    assert result["user_id"].tolist() == [
        "100", "300"
    ]


def test_unknown_exclusion_has_no_effect(ranked):

    result = exclude_candidates(
        ranked,
        excluded_user_ids={"999"},
    )

    pd.testing.assert_frame_equal(
        ranked,
        result,
    )


def test_string_exclusion_rejected(ranked):

    with pytest.raises(TypeError):

        exclude_candidates(
            ranked,
            excluded_user_ids="200",
        )


def test_first_batch(ranked):

    batch = select_trimming_batch(
        ranked,
        policy=TrimmingPolicy(max_batch_size=2),
    )

    assert batch["user_id"].tolist() == [
        "200", "400"
    ]


def test_second_batch(ranked):

    batch = select_trimming_batch(
        ranked,
        policy=TrimmingPolicy(max_batch_size=2),
        batch_number=2,
    )

    assert batch["user_id"].tolist() == [
        "100", "300"
    ]


def test_batches_do_not_overlap(ranked):

    policy = TrimmingPolicy(max_batch_size=2)

    first = select_trimming_batch(
        ranked, policy, batch_number=1
    )

    second = select_trimming_batch(
        ranked, policy, batch_number=2
    )

    assert set(first["user_id"]).isdisjoint(
        second["user_id"]
    )


def test_partial_final_batch(ranked):

    batch = select_trimming_batch(
        ranked,
        policy=TrimmingPolicy(max_batch_size=3),
        batch_number=2,
    )

    assert batch["user_id"].tolist() == ["300"]


def test_batch_beyond_population(ranked):

    batch = select_trimming_batch(
        ranked,
        policy=TrimmingPolicy(max_batch_size=2),
        batch_number=10,
    )

    assert batch.empty


def test_exclusions_applied_before_selection(ranked):

    batch = select_trimming_batch(
        ranked,
        policy=TrimmingPolicy(max_batch_size=2),
        excluded_user_ids={"200"},
    )

    assert batch["user_id"].tolist() == [
        "400", "100"
    ]


def test_all_candidates_excluded(ranked):

    batch = select_trimming_batch(
        ranked,
        excluded_user_ids=set(ranked["user_id"]),
    )

    assert batch.empty


@pytest.mark.parametrize(
    "batch_number",
    [0, -1, True, 1.5, "1"],
)
def test_invalid_batch_number(
        ranked, batch_number
):

    with pytest.raises(ValueError):

        select_trimming_batch(
            ranked,
            batch_number=batch_number,
        )


def test_batch_selection_does_not_modify_input(
        ranked,
):

    original = ranked.copy(deep=True)

    select_trimming_batch(
        ranked,
        excluded_user_ids={"200"},
    )

    pd.testing.assert_frame_equal(
        ranked,
        original,
    )


def test_batch_metrics(evaluated, ranked):

    batch = select_trimming_batch(
        ranked,
        policy=TrimmingPolicy(max_batch_size=2),
    )

    metrics = calculate_batch_metrics(
        evaluated,
        ranked,
        batch,
    )

    assert metrics == {
        "total_evaluated": 6,
        "total_candidates": 4,
        "proposed_batch_size": 2,
        "remaining_candidates_outside_batch": 2,
        "projected_remaining_followers": 4,
        "projected_remaining_accounts": 4,
        "projected_reduction_pct": 33.33,
        "batch_requiring_verification": 1,
    }

def test_empty_batch_metrics(evaluated, ranked):

    metrics = calculate_batch_metrics(
        evaluated,
        ranked,
        ranked.iloc[0:0],
    )

    assert metrics["proposed_batch_size"] == 0

    assert metrics[
               "projected_remaining_followers"
           ] == 6

    assert metrics["projected_reduction_pct"] == 0


def test_empty_audience(evaluated):

    empty = evaluated.iloc[0:0]

    ranked = rank_trim_candidates(empty)

    batch = select_trimming_batch(ranked)

    metrics = calculate_batch_metrics(
        empty,
        ranked,
        batch,
    )

    assert ranked.empty
    assert batch.empty

    assert all(
        value == 0
        for value in metrics.values()
    )


def test_non_candidate_batch_rejected(
        evaluated, ranked
):

    invalid_batch = evaluated.loc[
        evaluated["user_id"] == "500"
        ]

    with pytest.raises(ValueError):

        calculate_batch_metrics(
            evaluated,
            ranked,
            invalid_batch,
        )


def test_duplicate_batch_accounts_rejected(
        evaluated, ranked
):

    batch = pd.concat([
        ranked.iloc[[0]],
        ranked.iloc[[0]],
    ])

    with pytest.raises(ValueError):

        calculate_batch_metrics(
            evaluated,
            ranked,
            batch,
        )


def test_candidate_count_cannot_exceed_audience(
        evaluated, ranked
):

    with pytest.raises(ValueError):

        calculate_batch_metrics(
            evaluated.iloc[0:1],
            ranked,
            ranked.iloc[0:0],
        )
