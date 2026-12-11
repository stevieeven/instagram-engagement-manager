
"""Generate read-only audience trimming manifests."""

import hashlib
import json

from dataclasses import asdict
from datetime import datetime, timezone

import pandas as pd

from src.trimming_policy import (
    TrimmingPolicy,
    normalize_reference_time,
)


MANIFEST_VERSION = 1


def serialize_policy(policy: TrimmingPolicy) -> dict:
    """Convert a trimming policy into JSON-compatible data."""

    return asdict(policy)


def calculate_manifest_fingerprint(payload: dict) -> str:
    """Calculate a deterministic SHA-256 fingerprint."""

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


def create_trimming_manifest(
        batch: pd.DataFrame,
        selected_user_ids,
        policy: TrimmingPolicy,
        batch_fingerprint: str,
        reference_time: datetime | None = None,
) -> dict:
    """Generate a dry-run manifest from selected batch accounts."""

    if not isinstance(policy, TrimmingPolicy):
        raise TypeError(
            "policy must be a TrimmingPolicy."
        )

    if (
            not isinstance(batch_fingerprint, str)
            or not batch_fingerprint.strip()
    ):
        raise ValueError(
            "A batch fingerprint is required."
        )

    if isinstance(selected_user_ids, str):
        raise TypeError(
            "selected_user_ids must be a collection."
        )

    required_columns = {
        "user_id",
        "username",
        "candidate_rank",
        "trim_status",
        "trim_reason",
        "requires_reciprocal_verification",
    }

    missing = required_columns.difference(
        batch.columns
    )

    if missing:
        raise ValueError(
            f"Missing batch columns: {sorted(missing)}"
        )

    if batch["user_id"].isna().any():
        raise ValueError(
            "Batch contains missing user IDs."
        )

    batch_ids = (
        batch["user_id"]
        .astype(str)
        .str.strip()
    )

    if batch_ids.eq("").any():
        raise ValueError(
            "Batch contains empty user IDs."
        )

    if batch_ids.duplicated().any():
        raise ValueError(
            "Batch contains duplicate user IDs."
        )

    selected_ids = []

    for user_id in selected_user_ids:

        if not isinstance(user_id, str):
            raise TypeError(
                "Selected user IDs must be strings."
            )

        user_id = user_id.strip()

        if not user_id:
            raise ValueError(
                "Selected user IDs cannot be empty."
            )

        selected_ids.append(user_id)

    if not selected_ids:
        raise ValueError(
            "At least one account must be selected."
        )

    if len(selected_ids) != len(set(selected_ids)):
        raise ValueError(
            "Duplicate selected user IDs."
        )

    if len(selected_ids) > policy.max_batch_size:
        raise ValueError(
            "Selection exceeds the proposed batch size."
        )

    unknown_ids = set(selected_ids).difference(
        batch_ids
    )

    if unknown_ids:
        raise ValueError(
            "Selected accounts are not in the "
            f"proposed batch: {sorted(unknown_ids)}"
        )

    selected = batch.loc[
        batch_ids.isin(selected_ids)
    ].copy()

    if not (
            selected["trim_status"]
                    .eq("CANDIDATE")
                    .fillna(False)
                    .all()
    ):
        raise ValueError(
            "All selected accounts must be candidates."
        )

    selected = selected.sort_values(
        "candidate_rank"
    )

    accounts = []

    for _, row in selected.iterrows():

        username = row["username"]

        if (
                pd.isna(username)
                or not isinstance(username, str)
                or not username.strip()
        ):
            raise ValueError(
                "Selected account has an invalid username."
            )

        verification = row[
            "requires_reciprocal_verification"
        ]

        # Missing verification evidence is treated
        # conservatively.

        if pd.isna(verification):
            verification_required = True

        elif verification in (True, False):
            verification_required = bool(verification)

        else:
            raise ValueError(
                "Invalid reciprocal verification flag."
            )

        accounts.append({
            "user_id": str(row["user_id"]).strip(),
            "username": username,
            "candidate_rank": int(row["candidate_rank"]),
            "trim_reason": str(row["trim_reason"]),
            "requires_reciprocal_verification":
                verification_required,
        })

    created_at = normalize_reference_time(
        reference_time
    )

    payload = {
        "manifest_version": MANIFEST_VERSION,
        "operation": policy.operation.value,
        "status": "DRY_RUN",
        "execution_authorized": False,
        "created_at": created_at.isoformat(),
        "batch_fingerprint": batch_fingerprint,
        "policy": serialize_policy(policy),
        "proposed_batch_count": len(batch),
        "selected_count": len(accounts),
        "deselected_count": len(batch) - len(accounts),
        "verification_required_count": sum(
            account["requires_reciprocal_verification"]
            for account in accounts
        ),
        "accounts": accounts,
    }

    payload["manifest_fingerprint"] = (
        calculate_manifest_fingerprint(payload)
    )

    return payload


def verify_manifest_fingerprint(manifest: dict) -> bool:
    """Check whether a manifest matches its fingerprint."""

    if not isinstance(manifest, dict):
        return False

    expected = manifest.get("manifest_fingerprint")

    if not isinstance(expected, str):
        return False

    payload = {
        key: value
        for key, value in manifest.items()
        if key != "manifest_fingerprint"
    }

    try:
        actual = calculate_manifest_fingerprint(
            payload
        )

    except (TypeError, ValueError):
        return False

    return actual == expected


def serialize_manifest(manifest: dict) -> str:
    """Serialize a valid dry-run manifest."""

    if not verify_manifest_fingerprint(manifest):
        raise ValueError(
            "Manifest fingerprint validation failed."
        )

    if manifest.get("status") != "DRY_RUN":
        raise ValueError(
            "Only dry-run manifests are supported."
        )

    if manifest.get("execution_authorized") is not False:
        raise ValueError(
            "Manifest cannot authorize execution."
        )

    return json.dumps(
        manifest,
        indent=2,
        ensure_ascii=False,
        allow_nan=False,
    )
