from enum import Enum


class RelationshipAction(str, Enum):

    REMOVE_FOLLOWER = "REMOVE_FOLLOWER"

    UNFOLLOW_ACCOUNT = "UNFOLLOW_ACCOUNT"


class ActionStatus(str, Enum):

    PENDING = "PENDING"

    CANCELLED = "CANCELLED"

    FAILED = "FAILED"

    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"

    COMPLETED = "COMPLETED"


ACTION_LABELS = {
    RelationshipAction.REMOVE_FOLLOWER:
        "Remove Follower",

    RelationshipAction.UNFOLLOW_ACCOUNT:
        "Unfollow Account",
}


ACTION_DESCRIPTIONS = {
    RelationshipAction.REMOVE_FOLLOWER:
        "Remove this account from your followers.",

    RelationshipAction.UNFOLLOW_ACCOUNT:
        "Stop following this account.",
}