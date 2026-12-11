
"""Validate proposed audience trimming selections."""

from dataclasses import dataclass
from enum import Enum

import pandas as pd

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
)


class ValidationStatus(str, Enum):

    PASS = "PASS"
    PASS_WITH_WARNINGS = "PASS_WITH_WARNINGS"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class AccountValidationResult:

    user_id: str
    username: str
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def status(self) -> ValidationStatus:

        if self.blockers:
            return ValidationStatus.BLOCKED

        if self.warnings:
            return ValidationStatus.PASS_WITH_WARNINGS

        return ValidationStatus.PASS


@dataclass(frozen=True)
class BatchValidationResult:

    accounts: tuple[AccountValidationResult, ...]
    batch_blockers: tuple[str, ...] = ()

    @property
    def selected_count(self) -> int:

        return len(self.accounts)

    @property
    def blocked_count(self) -> int:

        return sum(
            account.status == ValidationStatus.BLOCKED
            for account in self.accounts
        )

    @property
    def warning_count(self) -> int:

        return sum(
            bool(account.warnings)
            for account in self.accounts
        )

    @property
    def reviewable_count(self) -> int:

        return self.selected_count - self.blocked_count

    @property
    def status(self) -> ValidationStatus:

        if self.batch_blockers or self.blocked_count:
            return ValidationStatus.BLOCKED

        if self.warning_count:
            return ValidationStatus.PASS_WITH_WARNINGS

        return ValidationStatus.PASS

    @property
    def can_confirm(self) -> bool:

        return self.status != ValidationStatus.BLOCKED


def matches(value, expected) -> bool:

    return bool(
        pd.notna(value) and value == expected
    )


def validate_trim_account(
        account: pd.Series,
        policy: TrimmingPolicy,
) -> AccountValidationResult:

    blockers = []
    warnings = []

    raw_user_id = account.get("user_id")

    user_id = (
        str(raw_user_id).strip()
        if pd.notna(raw_user_id)
        else ""
    )

    username = str(
        account.get("username", "")
    )

    # --------------------------------------------------
    # IDENTITY AND CANDIDATE VALIDATION
    # --------------------------------------------------

    if not user_id:
        blockers.append("Missing stable account ID")

    if not matches(
            account.get("identity_status"),
            "MATCHED",
    ):
        blockers.append("Account identity unresolved")

    if not matches(
            account.get("trim_status"),
            "CANDIDATE",
    ):
        blockers.append("Account is not a trimming candidate")

    # --------------------------------------------------
    # DIRECTIONAL RELATIONSHIP VALIDATION
    # --------------------------------------------------

    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:

        target_flag = "is_follower"
        target_snapshot = "in_latest_follower_snapshot"
        target_status = "follower_membership_status"
        whitelist_flag = "is_follower_whitelisted"

        reciprocal_flag = "is_following"
        reciprocal_snapshot = "in_latest_following_snapshot"
        reciprocal_status = "following_membership_status"

    elif policy.operation == TrimOperation.UNFOLLOW_ACCOUNTS:

        target_flag = "is_following"
        target_snapshot = "in_latest_following_snapshot"
        target_status = "following_membership_status"
        whitelist_flag = "is_following_whitelisted"

        reciprocal_flag = "is_follower"
        reciprocal_snapshot = "in_latest_follower_snapshot"
        reciprocal_status = "follower_membership_status"

    else:

        raise ValueError("Unsupported trimming operation")

    if not matches(account.get(target_flag), 1):
        blockers.append("Target relationship unavailable")

    if not matches(account.get(target_snapshot), 1):
        blockers.append(
            "Target relationship not observed in latest snapshot"
        )

    if not matches(account.get(target_status), "OBSERVED"):
        blockers.append("Target membership not verified")

    # --------------------------------------------------
    # WHITELIST PROTECTION
    # --------------------------------------------------

    if matches(account.get(whitelist_flag), 1):

        blockers.append("Whitelisted account")

    elif not matches(account.get(whitelist_flag), 0):

        blockers.append("Whitelist status unavailable")

    # --------------------------------------------------
    # RECIPROCAL MEMBERSHIP
    # --------------------------------------------------

    known_mutual = (
            matches(account.get("is_mutual"), 1)
            or matches(account.get(reciprocal_snapshot), 1)
            or matches(
        account.get(reciprocal_status),
        "OBSERVED",
    )
    )

    confirmed_non_mutual = (
            not known_mutual
            and matches(account.get(reciprocal_flag), 0)
            and matches(
        account.get(reciprocal_status),
        "CONFIRMED_ABSENT",
    )
    )

    if known_mutual:

        if policy.protect_mutual_connections:

            blockers.append(
                "Protected mutual connection"
            )

        else:

            warnings.append(
                "Known mutual connection; protection disabled"
            )

    elif not confirmed_non_mutual:

        # Uncertainty is advisory, not a hard blocker.

        warnings.append(
            "Reciprocal membership not confirmed"
        )

    return AccountValidationResult(
        user_id=user_id,
        username=username,
        blockers=tuple(blockers),
        warnings=tuple(warnings),
    )


def validate_trimming_batch(
        selected: pd.DataFrame,
        policy: TrimmingPolicy,
) -> BatchValidationResult:

    if not isinstance(policy, TrimmingPolicy):

        raise TypeError(
            "policy must be a TrimmingPolicy"
        )

    batch_blockers = []

    if selected.empty:

        batch_blockers.append(
            "No accounts selected"
        )

    if len(selected) > policy.max_batch_size:

        batch_blockers.append(
            "Selection exceeds maximum batch size"
        )

    if "user_id" not in selected.columns:

        return BatchValidationResult(
            accounts=(),
            batch_blockers=tuple(
                batch_blockers
                + ["Missing user_id column"]
            ),
        )

    user_ids = (
        selected["user_id"]
        .astype("string")
        .str.strip()
    )

    if user_ids.duplicated().any():

        batch_blockers.append(
            "Duplicate account IDs"
        )

    results = tuple(
        validate_trim_account(account, policy)
        for _, account in selected.iterrows()
    )

    return BatchValidationResult(
        accounts=results,
        batch_blockers=tuple(batch_blockers),
    )


def confirm_trimming_batch(
        result: BatchValidationResult,
        warnings_acknowledged: bool = False,
) -> bool:
    """Confirm a local review, not Instagram execution."""

    if not isinstance(warnings_acknowledged, bool):

        raise TypeError(
            "warnings_acknowledged must be boolean"
        )

    if not result.can_confirm:

        return False

    if result.warning_count and not warnings_acknowledged:

        return False

    return True
