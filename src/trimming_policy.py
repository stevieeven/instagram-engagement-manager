
"""Configurable policies for audience trimming previews."""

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


DEFAULT_ENGAGEMENT_TYPES = (
    EngagementType.POST_LIKE,
    EngagementType.POST_COMMENT,
    EngagementType.STORY_LIKE,
)


@dataclass(frozen=True)
class TrimmingPolicy:
    """
    Immutable parameters for generating trimming previews.

    A policy identifies potential candidates.
    It does not authorize relationship changes.
    """

    operation: TrimOperation = (
        TrimOperation.REMOVE_FOLLOWERS
    )

    lookback_days: int = 90

    max_observed_engagements: int = 0

    new_connection_grace_days: int = 14

    max_batch_size: int = 25

    protect_mutual_connections: bool = True

    protect_whitelisted_accounts: bool = True

    engagement_types: tuple[EngagementType, ...] = (
        DEFAULT_ENGAGEMENT_TYPES
    )

    def __post_init__(self):

        if not isinstance(self.operation, TrimOperation):
            raise ValueError("Invalid trimming operation")

        integer_parameters = {
            "lookback_days": (self.lookback_days, 1),
            "max_observed_engagements": (
                self.max_observed_engagements, 0
            ),
            "new_connection_grace_days": (
                self.new_connection_grace_days, 0
            ),
            "max_batch_size": (self.max_batch_size, 1),
        }

        for name, (value, minimum) in (
                integer_parameters.items()
        ):

            if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or value < minimum
            ):
                raise ValueError(
                    f"{name} must be an integer "
                    f"greater than or equal to {minimum}"
                )

        boolean_parameters = {
            "protect_mutual_connections": (
                self.protect_mutual_connections
            ),
            "protect_whitelisted_accounts": (
                self.protect_whitelisted_accounts
            ),
        }

        for name, value in boolean_parameters.items():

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
                "Unsupported engagement type"
            )

        if len(set(self.engagement_types)) != len(
                self.engagement_types
        ):
            raise ValueError(
                "Duplicate engagement types are not allowed"
            )

    @property
    def uses_engagement(self) -> bool:

        return (
                self.operation
                == TrimOperation.REMOVE_FOLLOWERS
        )

    def engagement_cutoff(
            self,
            reference_time: datetime | None = None,
    ) -> datetime:

        reference_time = normalize_reference_time(
            reference_time
        )

        return reference_time - timedelta(
            days=self.lookback_days
        )

    def connection_grace_cutoff(
            self,
            reference_time: datetime | None = None,
    ) -> datetime:

        reference_time = normalize_reference_time(
            reference_time
        )

        return reference_time - timedelta(
            days=self.new_connection_grace_days
        )


def normalize_reference_time(
        reference_time: datetime | None = None,
) -> datetime:
    """Return a timezone-aware UTC reference time."""

    if reference_time is None:
        return datetime.now(timezone.utc)

    if not isinstance(reference_time, datetime):
        raise TypeError(
            "reference_time must be a datetime"
        )

    if reference_time.utcoffset() is None:
        raise ValueError(
            "reference_time must be timezone-aware"
        )

    return reference_time.astimezone(timezone.utc)


DEFAULT_TRIMMING_POLICY = TrimmingPolicy()
