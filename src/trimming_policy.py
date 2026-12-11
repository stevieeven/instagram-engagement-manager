
"""Configurable policies for audience trimming."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum


class TrimOperation(str, Enum):
    REMOVE_FOLLOWERS = "REMOVE_FOLLOWERS"
    UNFOLLOW_ACCOUNTS = "UNFOLLOW_ACCOUNTS"


class EngagementType(str, Enum):
    POST_LIKE = "post_like"
    POST_COMMENT = "post_comment"
    STORY_LIKE = "story_like"


class FollowingRelationshipFilter(str, Enum):
    ALL_OBSERVED = "ALL_OBSERVED"
    FOLLOWING_ONLY_OBSERVED = "FOLLOWING_ONLY_OBSERVED"
    CONFIRMED_NON_MUTUAL = "CONFIRMED_NON_MUTUAL"


class FollowingSortOrder(str, Enum):
    OLDEST_FIRST = "OLDEST_FIRST"
    NEWEST_FIRST = "NEWEST_FIRST"
    ALPHABETICAL = "ALPHABETICAL"


DEFAULT_ENGAGEMENT_TYPES = (
    EngagementType.POST_LIKE,
    EngagementType.POST_COMMENT,
    EngagementType.STORY_LIKE,
)


@dataclass(frozen=True)
class TrimmingPolicy:
    """Immutable configuration for audience trimming previews."""

    # Operation
    operation: TrimOperation = TrimOperation.REMOVE_FOLLOWERS

    # Follower trimming parameters
    lookback_days: int = 90
    max_observed_engagements: int = 0
    new_connection_grace_days: int = 14

    # Shared batch and protection parameters
    max_batch_size: int = 25
    protect_mutual_connections: bool = True
    protect_whitelisted_accounts: bool = True

    engagement_types: tuple[EngagementType, ...] = (
        DEFAULT_ENGAGEMENT_TYPES
    )

    # Following trimming parameters
    following_relationship_filter: FollowingRelationshipFilter = (
        FollowingRelationshipFilter.FOLLOWING_ONLY_OBSERVED
    )

    minimum_following_age_days: int = 365

    following_sort_order: FollowingSortOrder = (
        FollowingSortOrder.OLDEST_FIRST
    )

    def __post_init__(self) -> None:
        """Validate policy configuration."""

        if not isinstance(self.operation, TrimOperation):
            raise ValueError("Invalid trimming operation")

        integer_parameters = (
            ("lookback_days", self.lookback_days, 1),
            (
                "max_observed_engagements",
                self.max_observed_engagements,
                0,
            ),
            (
                "new_connection_grace_days",
                self.new_connection_grace_days,
                0,
            ),
            ("max_batch_size", self.max_batch_size, 1),
            (
                "minimum_following_age_days",
                self.minimum_following_age_days,
                0,
            ),
        )

        for name, value, minimum in integer_parameters:
            if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or value < minimum
            ):
                raise ValueError(
                    f"{name} must be an integer "
                    f"greater than or equal to {minimum}"
                )

        boolean_parameters = (
            (
                "protect_mutual_connections",
                self.protect_mutual_connections,
            ),
            (
                "protect_whitelisted_accounts",
                self.protect_whitelisted_accounts,
            ),
        )

        for name, value in boolean_parameters:
            if not isinstance(value, bool):
                raise TypeError(
                    f"{name} must be a boolean"
                )

        if not isinstance(self.engagement_types, tuple):
            raise TypeError(
                "engagement_types must be a tuple"
            )

        if not self.engagement_types:
            raise ValueError(
                "At least one engagement type is required"
            )

        if not all(
                isinstance(value, EngagementType)
                for value in self.engagement_types
        ):
            raise ValueError(
                "Invalid engagement type"
            )

        if len(set(self.engagement_types)) != len(
                self.engagement_types
        ):
            raise ValueError(
                "Duplicate engagement types are not allowed"
            )

        if not isinstance(
                self.following_relationship_filter,
                FollowingRelationshipFilter,
        ):
            raise ValueError(
                "Invalid following relationship filter"
            )

        if not isinstance(
                self.following_sort_order,
                FollowingSortOrder,
        ):
            raise ValueError(
                "Invalid following sort order"
            )

    @property
    def uses_engagement(self) -> bool:
        """Whether the selected operation uses engagement."""

        return self.operation == TrimOperation.REMOVE_FOLLOWERS

    def engagement_cutoff(
            self,
            reference_time: datetime | None = None,
    ) -> datetime:
        """Return the beginning of the engagement window."""

        return normalize_reference_time(
            reference_time
        ) - timedelta(
            days=self.lookback_days
        )

    def connection_grace_cutoff(
            self,
            reference_time: datetime | None = None,
    ) -> datetime:
        """Return the cutoff for new connection protection."""

        return normalize_reference_time(
            reference_time
        ) - timedelta(
            days=self.new_connection_grace_days
        )

    def following_age_cutoff(
            self,
            reference_time: datetime | None = None,
    ) -> datetime:
        """Return the cutoff for minimum following age."""

        return normalize_reference_time(
            reference_time
        ) - timedelta(
            days=self.minimum_following_age_days
        )


def normalize_reference_time(
        reference_time: datetime | None = None,
) -> datetime:
    """Normalize a timezone-aware reference time to UTC."""

    if reference_time is None:
        return datetime.now(timezone.utc)

    if not isinstance(reference_time, datetime):
        raise TypeError(
            "reference_time must be a datetime"
        )

    if (
            reference_time.tzinfo is None
            or reference_time.utcoffset() is None
    ):
        raise ValueError(
            "reference_time must be timezone-aware"
        )

    return reference_time.astimezone(timezone.utc)


DEFAULT_TRIMMING_POLICY = TrimmingPolicy()
