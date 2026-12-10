from src.relationship_actions import (
    RelationshipAction,
    ActionStatus,
    ACTION_LABELS,
    ACTION_DESCRIPTIONS,
)


def test_supported_relationship_actions():

    assert {
               action.value
               for action in RelationshipAction
           } == {
               "REMOVE_FOLLOWER",
               "UNFOLLOW_ACCOUNT",
           }


def test_supported_action_statuses():

    assert {
               status.value
               for status in ActionStatus
           } == {
               "PENDING",
               "CANCELLED",
               "FAILED",
               "OUTCOME_UNKNOWN",
               "COMPLETED",
           }


def test_action_labels_complete():

    assert set(ACTION_LABELS) == set(
        RelationshipAction
    )


def test_action_descriptions_complete():

    assert set(ACTION_DESCRIPTIONS) == set(
        RelationshipAction
    )


def test_action_labels_unique():

    assert len(set(ACTION_LABELS.values())) == len(
        RelationshipAction
    )


def test_action_values_distinct():

    assert (
            RelationshipAction.REMOVE_FOLLOWER
            != RelationshipAction.UNFOLLOW_ACCOUNT
    )