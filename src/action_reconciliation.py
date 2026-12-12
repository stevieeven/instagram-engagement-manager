
"""Reconcile audience membership using verified action evidence."""

import pandas as pd

from src.database import get_connection


def load_verified_relationship_evidence() -> pd.DataFrame:

    """Load verified relationship observations from action history."""

    conn = get_connection()

    try:

        return pd.read_sql_query(
            """
            SELECT
                action_id,
                user_id,
                verified_at,
                CASE
                    WHEN status = 'COMPLETED'
                        THEN following_after
                    WHEN status = 'ALREADY_ABSENT'
                        THEN following_before
                END AS verified_following,
                CASE
                    WHEN status = 'COMPLETED'
                        THEN followed_by_after
                    WHEN status = 'ALREADY_ABSENT'
                        THEN followed_by_before
                END AS verified_follower
            FROM relationship_action_history
            WHERE status IN (
                'COMPLETED',
                'ALREADY_ABSENT'
            )
            AND verified_at IS NOT NULL
            ORDER BY
                julianday(verified_at),
                action_id
            """,
            conn,
        )

    finally:

        conn.close()


def parse_timestamp(value):

    return pd.to_datetime(
        value,
        utc=True,
        errors="coerce",
    )


def matches(value, expected):

    return bool(
        pd.notna(value) and value == expected
    )


def get_membership_evidence_timestamp(
        row: pd.Series,
        direction: str,
):
    """Determine the timestamp of reliable snapshot evidence."""

    if direction not in ("follower", "following"):
        raise ValueError("Invalid relationship direction")

    observed_at = parse_timestamp(
        row.get(f"{direction}_observed_at")
    )

    membership_status = row.get(
        f"{direction}_membership_status"
    )

    snapshot_complete = row.get(
        f"{direction}_snapshot_complete"
    )

    snapshot_completed_at = parse_timestamp(
        row.get(f"{direction}_snapshot_completed_at")
    )

    if (
            matches(membership_status, "CONFIRMED_ABSENT")
            and matches(snapshot_complete, 1)
            and pd.notna(snapshot_completed_at)
    ):
        return snapshot_completed_at

    return observed_at

def reconcile_audience(
        audience: pd.DataFrame,
        evidence: pd.DataFrame,
) -> pd.DataFrame:

    """Apply newer verified membership evidence."""

    reconciled = audience.copy(deep=True)

    reconciled["follower_action_reconciled"] = False
    reconciled["following_action_reconciled"] = False

    reconciled["follower_action_id"] = pd.NA
    reconciled["following_action_id"] = pd.NA

    reconciled["follower_action_verified_at"] = pd.NA
    reconciled["following_action_verified_at"] = pd.NA

    if evidence.empty:

        return reconciled

    observations = evidence.copy()

    observations["_verified_at"] = pd.to_datetime(
        observations["verified_at"],
        utc=True,
        errors="coerce",
    )

    observations = observations.dropna(
        subset=["_verified_at", "user_id"]
    )

    observations = observations.sort_values(
        ["_verified_at", "action_id"]
    )

    for direction, evidence_column in (
            ("follower", "verified_follower"),
            ("following", "verified_following"),
    ):

        valid = observations[
            observations[evidence_column].isin([0, 1])
        ]

        latest = valid.drop_duplicates(
            subset=["user_id"],
            keep="last",
        )

        membership_column = f"is_{direction}"
        status_column = f"{direction}_membership_status"

        for observation in latest.itertuples(index=False):

            mask = (
                    reconciled["user_id"].astype("string")
                    .eq(str(observation.user_id))
                    .fillna(False)
                    & reconciled["identity_status"].eq("MATCHED")
            )

            for index in reconciled.index[mask]:

                observed_at = get_membership_evidence_timestamp(
                    reconciled.loc[index],
                    direction,
                )

                verified_at = observation._asdict()[
                    "verified_at"
                ]

                verified_time = parse_timestamp(verified_at)

                if (
                        pd.notna(observed_at)
                        and observed_at >= verified_time
                ):

                    continue

                membership = int(
                    getattr(observation, evidence_column)
                )

                reconciled.at[
                    index, membership_column
                ] = membership

                reconciled.at[
                    index, status_column
                ] = (
                    "OBSERVED"
                    if membership == 1
                    else "CONFIRMED_ABSENT"
                )

                reconciled.at[
                    index,
                    f"{direction}_action_reconciled",
                ] = True

                reconciled.at[
                    index,
                    f"{direction}_action_id",
                ] = observation.action_id

                reconciled.at[
                    index,
                    f"{direction}_action_verified_at",
                ] = verified_at

    # Recalculate current mutual membership.
    # Historical snapshot indicators remain unchanged.

    for index, row in reconciled.iterrows():

        follower = row["is_follower"]
        following = row["is_following"]

        if matches(follower, 1) and matches(following, 1):

            mutual = 1

        elif matches(follower, 0) or matches(following, 0):

            mutual = 0

        else:

            mutual = None

        reconciled.at[index, "is_mutual"] = mutual

    return reconciled


def reconcile_with_action_history(
        audience: pd.DataFrame,
) -> pd.DataFrame:

    evidence = load_verified_relationship_evidence()

    return reconcile_audience(
        audience,
        evidence,
    )
