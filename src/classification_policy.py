
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum


class ClassificationStatus(str, Enum):

    ACTIVE_CONFIRMED = "ACTIVE_CONFIRMED"
    ACTIVE_INFERRED = "ACTIVE_INFERRED"
    INACTIVE_CANDIDATE = "INACTIVE_CANDIDATE"
    INSUFFICIENT_COVERAGE = "INSUFFICIENT_COVERAGE"
    IDENTITY_UNRESOLVED = "IDENTITY_UNRESOLVED"
    NEW_FOLLOWER = "NEW_FOLLOWER"
    PROTECTED = "PROTECTED"


@dataclass(frozen=True)
class ClassificationPolicy:

    lookback_days: int = 90
    new_follower_grace_days: int = 14

    protect_mutual_relationships: bool = True
    protect_whitelisted_accounts: bool = True

    require_manual_review: bool = True
    allow_automatic_removal: bool = False

    def __post_init__(self):

        if (
                type(self.lookback_days) is not int
                or self.lookback_days <= 0
        ):
            raise ValueError(
                "Lookback days must be a positive integer."
            )

        if (
                type(self.new_follower_grace_days) is not int
                or self.new_follower_grace_days < 0
        ):
            raise ValueError(
                "Grace period must be a non-negative integer."
            )

        boolean_fields = (
            self.protect_mutual_relationships,
            self.protect_whitelisted_accounts,
            self.require_manual_review,
            self.allow_automatic_removal
        )

        if any(type(value) is not bool for value in boolean_fields):
            raise ValueError(
                "Policy flags must be boolean values."
            )

        if not self.require_manual_review:
            raise ValueError(
                "Manual review must remain enabled."
            )

        if self.allow_automatic_removal:
            raise ValueError(
                "Automatic removal is not supported."
            )

    @staticmethod
    def normalize_reference_time(
            reference_time: datetime
    ) -> datetime:

        if (
                reference_time.tzinfo is None
                or reference_time.utcoffset() is None
        ):
            raise ValueError(
                "Reference time must be timezone-aware."
            )

        return reference_time.astimezone(timezone.utc)

    def engagement_cutoff(
            self,
            reference_time: datetime
    ) -> datetime:

        reference_time = self.normalize_reference_time(
            reference_time
        )

        return reference_time - timedelta(
            days=self.lookback_days
        )

    def new_follower_cutoff(
            self,
            reference_time: datetime
    ) -> datetime:

        reference_time = self.normalize_reference_time(
            reference_time
        )

        return reference_time - timedelta(
            days=self.new_follower_grace_days
        )


DEFAULT_POLICY = ClassificationPolicy()
