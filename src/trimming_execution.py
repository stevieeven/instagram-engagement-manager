
"""Controlled Instagram relationship execution."""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from src.trimming_policy import TrimOperation


class ExecutionStatus(str, Enum):

    COMPLETED = "COMPLETED"
    ALREADY_ABSENT = "ALREADY_ABSENT"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"


@dataclass(frozen=True)
class RelationshipState:

    following: bool
    followed_by: bool

    @property
    def is_mutual(self) -> bool:

        return self.following and self.followed_by


@dataclass(frozen=True)
class ExecutionResult:

    user_id: str
    operation: TrimOperation
    status: ExecutionStatus
    message: str
    started_at: str
    completed_at: str
    before: RelationshipState | None = None
    after: RelationshipState | None = None
    action_attempted: bool = False
    api_reported_success: bool | None = None
    verified_at: str | None = None


def utc_now() -> str:

    return datetime.now(timezone.utc).isoformat()


def normalize_user_id(user_id: str) -> str:

    if not isinstance(user_id, str):
        raise TypeError("User ID must be a string")

    user_id = user_id.strip()

    if not user_id.isascii() or not user_id.isdigit():
        raise ValueError("A numeric user ID is required")

    return user_id


def read_relationship(
        client,
        user_id: str,
) -> RelationshipState:

    relationship = client.user_friendship_v1(user_id)

    if relationship is None:

        raise RuntimeError(
            "Relationship lookup returned no data"
        )

    if str(relationship.user_id) != user_id:

        raise RuntimeError(
            "Relationship response identity mismatch"
        )

    required_fields = {
        "following",
        "followed_by",
    }

    supplied_fields = getattr(
        relationship,
        "model_fields_set",
        set(),
    )

    if not required_fields.issubset(supplied_fields):

        raise RuntimeError(
            "Relationship response is incomplete"
        )

    following = relationship.following
    followed_by = relationship.followed_by

    if (
            not isinstance(following, bool)
            or not isinstance(followed_by, bool)
    ):

        raise RuntimeError(
            "Invalid relationship response"
        )

    return RelationshipState(
        following=following,
        followed_by=followed_by,
    )


def target_relationship_exists(
        state: RelationshipState,
        operation: TrimOperation,
) -> bool:

    if operation == TrimOperation.REMOVE_FOLLOWERS:

        return state.followed_by

    if operation == TrimOperation.UNFOLLOW_ACCOUNTS:

        return state.following

    raise ValueError("Unsupported trimming operation")


def execute_relationship_action(
        client,
        user_id: str,
        operation: TrimOperation,
        *,
        confirmed: bool = False,
        protect_mutual_connections: bool = True,
        is_whitelisted: bool | None = None,
) -> ExecutionResult:

    """Execute one explicitly confirmed relationship action."""

    user_id = normalize_user_id(user_id)

    if not isinstance(operation, TrimOperation):

        raise TypeError("Invalid trimming operation")

    if not isinstance(confirmed, bool):

        raise TypeError("confirmed must be boolean")

    if not isinstance(protect_mutual_connections, bool):

        raise TypeError(
            "protect_mutual_connections must be boolean"
        )

    started_at = utc_now()

    before = None
    after = None
    action_attempted = False
    api_reported_success = None
    verified_at = None

    def result(status, message):

        return ExecutionResult(
            user_id=user_id,
            operation=operation,
            status=status,
            message=message,
            started_at=started_at,
            completed_at=utc_now(),
            before=before,
            after=after,
            action_attempted=action_attempted,
            api_reported_success=api_reported_success,
            verified_at=verified_at,
        )

    # --------------------------------------------------
    # AUTHORIZATION AND LOCAL PROTECTIONS
    # --------------------------------------------------

    if not confirmed:

        return result(
            ExecutionStatus.CANCELLED,
            "Explicit confirmation required",
        )

    if not getattr(client, "user_id", None):

        return result(
            ExecutionStatus.BLOCKED,
            "Authenticated session required",
        )

    if str(client.user_id) == user_id:

        return result(
            ExecutionStatus.BLOCKED,
            "Cannot modify your own relationship",
        )

    if is_whitelisted is not False:

        return result(
            ExecutionStatus.BLOCKED,
            "Account is whitelisted or protection is unknown",
        )

    # --------------------------------------------------
    # LIVE PRE-ACTION VALIDATION
    # --------------------------------------------------

    try:

        before = read_relationship(
            client,
            user_id,
        )

        verified_at = utc_now()

    except Exception as exc:

        return result(
            ExecutionStatus.BLOCKED,
            f"Pre-action lookup failed: {type(exc).__name__}",
        )

    if not target_relationship_exists(before, operation):

        return result(
            ExecutionStatus.ALREADY_ABSENT,
            "Target relationship is already absent",
        )

    if protect_mutual_connections and before.is_mutual:

        return result(
            ExecutionStatus.BLOCKED,
            "Protected mutual connection",
        )

    # --------------------------------------------------
    # EXECUTE ONE ACTION
    # --------------------------------------------------

    # Pre-action evidence cannot verify a post-action state.
    # Clear the verification timestamp before modification.

    verified_at = None

    try:

        action_attempted = True

        if operation == TrimOperation.REMOVE_FOLLOWERS:

            response = client.user_remove_follower(user_id)

        else:

            response = client.user_unfollow(user_id)

        if isinstance(response, bool):

            api_reported_success = response

    except Exception as exc:

        return result(
            ExecutionStatus.OUTCOME_UNKNOWN,
            f"Action raised {type(exc).__name__}; "
            "stop and reconcile before retrying",
        )

    # --------------------------------------------------
    # INDEPENDENT POST-ACTION VERIFICATION
    # --------------------------------------------------

    verified_at = None

    try:

        after = read_relationship(
            client,
            user_id,
        )

        verified_at = utc_now()

    except Exception as exc:

        return result(
            ExecutionStatus.OUTCOME_UNKNOWN,
            f"Post-action lookup failed: {type(exc).__name__}",
        )

    if not target_relationship_exists(after, operation):

        return result(
            ExecutionStatus.COMPLETED,
            "Desired relationship state verified",
        )

    if api_reported_success is False:

        return result(
            ExecutionStatus.FAILED,
            "API reported failure and relationship remains",
        )

    return result(
        ExecutionStatus.OUTCOME_UNKNOWN,
        "Action response conflicts with observed relationship",
    )
