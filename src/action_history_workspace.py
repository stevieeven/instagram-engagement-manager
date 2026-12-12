
"""Read-only relationship action history workspace."""

import pandas as pd
import streamlit as st

from src.action_history import get_action_history


OPERATION_LABELS = {
    "REMOVE_FOLLOWERS": "Remove follower",
    "UNFOLLOW_ACCOUNTS": "Unfollow account",
}

STATUS_LABELS = {
    "COMPLETED": "Completed",
    "ALREADY_ABSENT": "Already absent",
    "BLOCKED": "Blocked",
    "CANCELLED": "Cancelled",
    "FAILED": "Failed",
    "OUTCOME_UNKNOWN": "Outcome unknown",
}


def load_history(limit: int = 1000) -> pd.DataFrame:

    """Retrieve persistent action history."""

    return pd.DataFrame(
        get_action_history(limit=limit)
    )


def render_history_metrics(history: pd.DataFrame):

    """Display action history summary metrics."""

    completed = history["status"].eq("COMPLETED")

    verified_absent = (
            history["status"].isin([
                "COMPLETED",
                "ALREADY_ABSENT",
            ])
            & history["verified_at"].notna()
    )

    api_completed = (
            completed
            & history["execution_source"].eq("API")
    )

    unknown = history["status"].eq(
        "OUTCOME_UNKNOWN"
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Recorded actions",
        len(history),
    )

    col2.metric(
        "Verified absent",
        int(verified_absent.sum()),
    )

    col3.metric(
        "API actions completed",
        int(api_completed.sum()),
    )

    col4.metric(
        "Unknown outcomes",
        int(unknown.sum()),
    )


def filter_history(
        history: pd.DataFrame,
        operation: str,
        status: str,
        source: str,
        search: str,
) -> pd.DataFrame:

    """Filter action history without modifying the input."""

    filtered = history.copy()

    if operation != "ALL":

        filtered = filtered[
            filtered["operation"].eq(operation)
        ]

    if status != "ALL":

        filtered = filtered[
            filtered["status"].eq(status)
        ]

    if source != "ALL":

        filtered = filtered[
            filtered["execution_source"].eq(source)
        ]

    if search.strip():

        search = search.strip()

        username_match = (
            filtered["username"]
            .astype("string")
            .str.contains(
                search,
                case=False,
                regex=False,
                na=False,
            )
        )

        user_id_match = (
            filtered["user_id"]
            .astype("string")
            .str.contains(
                search,
                regex=False,
                na=False,
            )
        )

        filtered = filtered[
            username_match | user_id_match
            ]

    return filtered.copy()


def format_history_table(
        history: pd.DataFrame,
) -> pd.DataFrame:

    """Prepare action history for presentation."""

    display = history[
        [
            "action_id",
            "username",
            "user_id",
            "operation",
            "execution_source",
            "status",
            "verified_at",
            "completed_at",
            "message",
        ]
    ].copy()

    display["operation"] = (
        display["operation"]
        .map(OPERATION_LABELS)
        .fillna(display["operation"])
    )

    display["status"] = (
        display["status"]
        .map(STATUS_LABELS)
        .fillna(display["status"])
    )

    for column in (
            "verified_at",
            "completed_at",
    ):

        display[column] = pd.to_datetime(
            display[column],
            utc=True,
            errors="coerce",
            format="mixed",
        ).dt.strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        )

    return display.rename(
        columns={
            "action_id": "Action ID",
            "username": "Username",
            "user_id": "User ID",
            "operation": "Operation",
            "execution_source": "Source",
            "status": "Outcome",
            "verified_at": "Verified at",
            "completed_at": "Completed at",
            "message": "Details",
        }
    )


def render_history_filters(
        history: pd.DataFrame,
) -> pd.DataFrame:

    """Render interactive history filters."""

    col1, col2, col3, col4 = st.columns(4)

    operation = col1.selectbox(
        "Operation",
        [
            "ALL",
            "REMOVE_FOLLOWERS",
            "UNFOLLOW_ACCOUNTS",
        ],
        format_func=lambda value: (
            "All operations"
            if value == "ALL"
            else OPERATION_LABELS[value]
        ),
        key="action_history_operation",
    )

    status = col2.selectbox(
        "Outcome",
        ["ALL", *STATUS_LABELS.keys()],
        format_func=lambda value: (
            "All outcomes"
            if value == "ALL"
            else STATUS_LABELS[value]
        ),
        key="action_history_status",
    )

    source = col3.selectbox(
        "Execution source",
        ["ALL", "MANUAL", "API"],
        format_func=lambda value: (
            "All sources"
            if value == "ALL"
            else value.title()
        ),
        key="action_history_source",
    )

    search = col4.text_input(
        "Search accounts",
        placeholder="Username or user ID",
        key="action_history_search",
    )

    return filter_history(
        history,
        operation,
        status,
        source,
        search,
    )


def sanitize_csv_value(value):

    """Prevent spreadsheet formula interpretation."""

    if isinstance(value, str):

        if value.lstrip().startswith(
                ("=", "+", "-", "@")
        ) or value.startswith(("\t", "\r", "\n")):

            return "'" + value

    return value


def render_history_export(
        history: pd.DataFrame,
):

    """Export filtered history with raw evidence."""

    export = history.copy()

    for column in export.columns:

        export[column] = export[column].map(
            sanitize_csv_value
        )

    csv = export.to_csv(
        index=False
    ).encode("utf-8-sig")

    st.download_button(
        label="Export action history",
        data=csv,
        file_name="relationship_action_history.csv",
        mime="text/csv",
        key="action_history_export",
    )


def render_action_history_workspace():

    """Render persistent relationship action history."""

    st.subheader("Relationship Action History")

    st.caption(
        "Persistent relationship outcomes and "
        "verified membership evidence."
    )

    try:

        history = load_history()

    except Exception as exc:

        st.error(
            f"Unable to load action history: {exc}"
        )

        return

    if history.empty:

        st.info(
            "No relationship actions have been "
            "recorded yet."
        )

        return

    render_history_metrics(history)

    st.caption(
        "Summary covers the latest 1,000 records. "
        "Counts represent historical records, "
        "not unique accounts or current membership."
    )

    st.divider()

    filtered = render_history_filters(history)

    st.caption(
        f"Showing {len(filtered):,} "
        f"of {len(history):,} records"
    )

    if filtered.empty:

        st.info(
            "No action records match the "
            "selected filters."
        )

        return

    display = format_history_table(filtered)

    st.dataframe(
        display,
        hide_index=True,
        width="stretch",
        height=350,
        column_config={
            "Action ID": st.column_config.NumberColumn(
                format="%d",
            ),
            "Username": st.column_config.TextColumn(
                width="medium",
            ),
            "Details": st.column_config.TextColumn(
                width="large",
            ),
        },
    )

    render_history_export(filtered)

    st.caption(
        "Historical records are preserved. "
        "Newer reliable membership evidence may "
        "supersede earlier observations."
    )
