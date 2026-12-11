
"""Read-only Streamlit audience trimming workspace."""

from math import ceil

import streamlit as st
import plotly.graph_objects as go

from src.trimming_policy import (
    TrimmingPolicy,
    TrimOperation,
    EngagementType,
    FollowingRelationshipFilter,
    FollowingSortOrder,
)

from src.trimming_engine import (
    generate_trimming_preview,
    calculate_trimming_metrics,
)

from src.trimming_batch import (
    rank_trim_candidates,
    exclude_candidates,
    select_trimming_batch,
    calculate_batch_metrics,
)


NEON_MAGENTA = "#D946EF"
ELECTRIC_CYAN = "#22D3EE"
ACID_LIME = "#A3E635"
NEUTRAL_GRAY = "#A1A1AA"


OPERATION_LABELS = {
    TrimOperation.REMOVE_FOLLOWERS: "Trim Followers",
    TrimOperation.UNFOLLOW_ACCOUNTS: "Trim Following",
}


RELATIONSHIP_LABELS = {
    FollowingRelationshipFilter.ALL_OBSERVED:
        "All observed following",

    FollowingRelationshipFilter.FOLLOWING_ONLY_OBSERVED:
        "Following only (observed)",

    FollowingRelationshipFilter.CONFIRMED_NON_MUTUAL:
        "Confirmed non-mutual",
}


SORT_LABELS = {
    FollowingSortOrder.OLDEST_FIRST: "Oldest first",
    FollowingSortOrder.NEWEST_FIRST: "Newest first",
    FollowingSortOrder.ALPHABETICAL: "Alphabetical",
}


AGE_LABELS = {
    0: "Any connection age",
    180: "At least 180 days",
    365: "At least 1 year",
    1095: "At least 3 years",
    1825: "At least 5 years",
    3650: "At least 10 years",
}


def get_operation_prefix(operation):

    if operation == TrimOperation.REMOVE_FOLLOWERS:
        return "trim_followers"

    return "trim_following"


def render_follower_parameters(prefix):
    """Render engagement-based trimming parameters."""

    a, b, c = st.columns(3)

    days = a.selectbox(
        "Lookback period (days)",
        [30, 60, 90, 180],
        index=2,
        key=f"{prefix}_days",
    )

    threshold = b.number_input(
        "Maximum observed engagements",
        min_value=0,
        value=0,
        step=1,
        key=f"{prefix}_threshold",
    )

    grace = c.number_input(
        "New connection grace (days)",
        min_value=0,
        max_value=365,
        value=14,
        step=1,
        key=f"{prefix}_grace",
    )

    types = st.multiselect(
        "Engagement types",
        list(EngagementType),
        default=list(EngagementType),
        format_func=lambda t: (
            t.value.replace("_", " ").title()
        ),
        key=f"{prefix}_types",
    )

    if not types:

        st.warning(
            "Select at least one engagement type."
        )

        return None

    return {
        "lookback_days": int(days),
        "max_observed_engagements": int(threshold),
        "new_connection_grace_days": int(grace),
        "engagement_types": tuple(types),
    }


def render_following_parameters(prefix):
    """Render relationship-based trimming parameters."""

    relationship = st.selectbox(
        "Relationship filter",
        list(FollowingRelationshipFilter),
        index=list(FollowingRelationshipFilter).index(
            FollowingRelationshipFilter.FOLLOWING_ONLY_OBSERVED
        ),
        format_func=lambda value: (
            RELATIONSHIP_LABELS[value]
        ),
        key=f"{prefix}_relationship",
    )

    a, b = st.columns(2)

    age = a.selectbox(
        "Minimum following age",
        list(AGE_LABELS),
        index=2,
        format_func=lambda value: AGE_LABELS[value],
        key=f"{prefix}_age",
    )

    sort_order = b.selectbox(
        "Ranking strategy",
        list(FollowingSortOrder),
        index=0,
        format_func=lambda value: SORT_LABELS[value],
        key=f"{prefix}_sort",
    )

    st.caption(
        "Following trimming uses relationship evidence "
        "and connection age, not engagement counts."
    )

    if (
            relationship
            == FollowingRelationshipFilter.FOLLOWING_ONLY_OBSERVED
    ):

        st.caption(
            "Following only (observed) does not establish "
            "confirmed non-mutual membership."
        )

    elif (
            relationship
            == FollowingRelationshipFilter.CONFIRMED_NON_MUTUAL
    ):

        st.caption(
            "Requires positive evidence that the account "
            "does not follow you."
        )

    return {
        "following_relationship_filter": relationship,
        "minimum_following_age_days": int(age),
        "following_sort_order": sort_order,
    }


def render_trimming_parameters(operation, prefix):
    """Build a directional trimming policy."""

    with st.expander(
            "Trimming Parameters",
            expanded=True,
    ):

        if operation == TrimOperation.REMOVE_FOLLOWERS:

            parameters = render_follower_parameters(
                prefix
            )

        else:

            parameters = render_following_parameters(
                prefix
            )

        a, b = st.columns(2)

        mutual = a.checkbox(
            "Protect mutual connections",
            value=True,
            key=f"{prefix}_mutual",
        )

        whitelist = b.checkbox(
            "Protect whitelisted accounts",
            value=True,
            key=f"{prefix}_whitelist",
        )

        if operation == TrimOperation.REMOVE_FOLLOWERS:

            size = st.number_input(
                "Proposed batch size",
                min_value=1,
                value=25,
                step=1,
                key=f"{prefix}_size",
            )

        else:

            size = st.selectbox(
                "Proposed batch size",
                [10, 25, 50, 100],
                index=1,
                key=f"{prefix}_size",
            )

    if parameters is None:
        return None

    if not mutual or not whitelist:

        st.warning(
            "A protection is disabled for this preview. "
            "This does not override execution safeguards."
        )

    return TrimmingPolicy(
        operation=operation,
        max_batch_size=int(size),
        protect_mutual_connections=mutual,
        protect_whitelisted_accounts=whitelist,
        **parameters,
    )


def render_trimming_analytics(
        evaluated,
        policy,
        prefix,
):
    """Render shared directional classification analytics."""

    metrics = calculate_trimming_metrics(evaluated)

    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:

        st.caption(
            "Uses current local observations and its own "
            "lookback, independent of the sidebar period. "
            "Zero observed engagement does not establish "
            "inactivity."
        )

    else:

        st.caption(
            "Uses reconciled following relationships and "
            "the latest local membership observations. "
            "Independent of the sidebar engagement period."
        )

    labels = [
        "Evaluated",
        "Candidates",
        "Protected",
        "Retained",
        "Unknown",
    ]

    values = [
        metrics["total_evaluated"],
        metrics["candidates"],
        metrics["protected"],
        metrics["retained"],
        metrics["unknown"],
    ]

    for col, label, value in zip(
            st.columns(5),
            labels,
            values,
    ):

        col.metric(label, f"{value:,}")

    if not evaluated.empty:

        fig = go.Figure(
            go.Pie(
                labels=labels[1:],
                values=values[1:],
                hole=.72,
                sort=False,
                marker=dict(
                    colors=[
                        NEON_MAGENTA,
                        ELECTRIC_CYAN,
                        ACID_LIME,
                        NEUTRAL_GRAY,
                    ]
                ),
            )
        )

        fig.update_layout(
            height=300,
            margin=dict(t=10, b=10, l=10, r=10),
            paper_bgcolor="rgba(0,0,0,0)",
            legend=dict(orientation="h"),
            annotations=[
                dict(
                    text=(
                        f"{len(evaluated):,}"
                        "<br>Evaluated"
                    ),
                    x=.5,
                    y=.5,
                    showarrow=False,
                )
            ],
        )

        st.plotly_chart(
            fig,
            width="stretch",
            key=f"{prefix}_distribution",
            config={"displayModeBar": False},
        )

    if metrics["candidates_requiring_verification"]:

        st.caption(
            f'{metrics["candidates_requiring_verification"]:,} '
            "candidates require reciprocal membership "
            "verification."
        )


def get_directory_columns(operation):
    """Return operation-specific display columns."""

    columns = {
        "candidate_rank": "Rank",
        "username": "Username",
    }

    if operation == TrimOperation.REMOVE_FOLLOWERS:

        columns.update({
            "follower_since": "Follower Since",
            "observed_engagements": "Observed Engagements",
        })

    else:

        columns.update({
            "following_since": "Following Since",
            "follower_membership_status":
                "Follower Membership",
        })

    columns.update({
        "requires_reciprocal_verification":
            "Verification Required",
        "trim_reason": "Reason",
    })

    return columns


def render_candidate_directory(
        ranked,
        columns,
        prefix,
):
    """Render the searchable ranked candidate directory."""

    st.subheader("Ranked Candidate Directory")

    if ranked.empty:

        st.info(
            "No candidates match these parameters."
        )

        return False

    search = st.text_input(
        "Search candidates",
        key=f"{prefix}_search",
    )

    visible = ranked.loc[
        ranked["username"].str.contains(
            search.strip(),
            case=False,
            regex=False,
            na=False,
        )
    ]

    st.dataframe(
        visible[list(columns)].rename(
            columns=columns
        ),
        hide_index=True,
        width="stretch",
        height=350,
    )

    st.caption(
        f"Showing {len(visible):,} of {len(ranked):,}. "
        "Search only filters the directory, "
        "not batch selection."
    )

    return True


def render_batch_export(
        batch,
        columns,
        policy,
        number,
        prefix,
):
    """Export a private, read-only batch preview."""

    export = batch[
        ["user_id", *columns]
    ].copy()

    export.insert(
        0,
        "operation",
        policy.operation.value,
    )

    # Neutralize spreadsheet formula prefixes.

    for column in export.select_dtypes(
            include=["object", "string"]
    ).columns:

        export[column] = export[column].map(
            lambda value: (
                "'" + value
                if isinstance(value, str)
                   and value.lstrip().startswith(
                    ("=", "+", "-", "@")
                )
                else value
            )
        )

    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:

        filename = (
            f"follower_trimming_preview_"
            f"{policy.lookback_days}d_"
            f"batch_{number}.csv"
        )

    else:

        filename = (
            f"following_trimming_preview_"
            f"{policy.minimum_following_age_days}d_"
            f"batch_{number}.csv"
        )

    st.download_button(
        "Export Proposed Batch (CSV)",
        export.to_csv(index=False).encode("utf-8-sig"),
        file_name=filename,
        mime="text/csv",
        key=f"{prefix}_export",
    )


def render_proposed_batch(
        evaluated,
        ranked,
        policy,
        columns,
        prefix,
):
    """Render exclusions, navigation and batch projections."""

    st.subheader("Proposed Batch")

    names = dict(
        zip(
            ranked["user_id"],
            ranked["username"],
        )
    )

    # Keep exclusions independent by operation.
    # Use stable IDs rather than usernames.

    exclusion_key = f"{prefix}_exclusions"

    prior = st.session_state.get(
        exclusion_key,
        [],
    )

    st.session_state[exclusion_key] = [
        uid for uid in prior if uid in names
    ]

    excluded = st.multiselect(
        "Exclude accounts from proposed batches",
        list(names),
        format_func=lambda uid: names[uid],
        key=exclusion_key,
    )

    available = exclude_candidates(
        ranked,
        excluded,
    )

    batch_count = ceil(
        len(available) / policy.max_batch_size
    )

    st.caption(
        f"{len(excluded):,} excluded | "
        f"{len(available):,} available | "
        f"{batch_count:,} proposed batches"
    )

    if not batch_count:

        st.info("All candidates are excluded.")

        return

    # Keep batch navigation independent by operation.

    batch_key = f"{prefix}_batch_number"

    previous = st.session_state.get(
        batch_key,
        1,
    )

    st.session_state[batch_key] = min(
        max(previous, 1),
        batch_count,
    )

    number = st.number_input(
        "Batch number",
        min_value=1,
        max_value=batch_count,
        step=1,
        key=batch_key,
    )

    batch = select_trimming_batch(
        ranked,
        policy=policy,
        excluded_user_ids=excluded,
        batch_number=int(number),
    )

    metrics = calculate_batch_metrics(
        evaluated,
        ranked,
        batch,
        policy=policy,
    )

    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:

        projection_label = (
            "Projected follower records"
        )

    else:

        projection_label = (
            "Projected following records"
        )

    labels = [
        "Proposed accounts",
        projection_label,
        "Projected reduction",
        "Verification required",
    ]

    values = [
        f"{len(batch):,}",
        f'{metrics["projected_remaining_accounts"]:,}',
        f'{metrics["projected_reduction_pct"]:.2f}%',
        f'{metrics["batch_requiring_verification"]:,}',
    ]

    for col, label, value in zip(
            st.columns(4),
            labels,
            values,
    ):

        col.metric(label, value)

    st.dataframe(
        batch[list(columns)].rename(
            columns=columns
        ),
        hide_index=True,
        width="stretch",
        height=400,
    )

    if metrics["batch_requiring_verification"]:

        st.warning(
            "Some proposed accounts require reciprocal "
            "membership verification. "
            "This batch is not authorized for execution."
        )

    render_batch_export(
        batch,
        columns,
        policy,
        number,
        prefix,
    )

    st.caption(
        "Private local preview. Projections refer to "
        "evaluated records, not confirmed live relationship "
        "counts. Batch numbering can change when data, "
        "parameters or exclusions change."
    )


def render_trimming_workspace():
    """Render the bidirectional Audience Trimmer."""

    st.header("Audience Trimmer")

    st.caption(
        "Quality of connection over quantity. "
        "Audience curation, not audience judgment."
    )

    operation = st.radio(
        "Trimming operation",
        list(TrimOperation),
        format_func=lambda value: (
            OPERATION_LABELS[value]
        ),
        horizontal=True,
        key="trim_operation",
    )

    prefix = get_operation_prefix(operation)

    if operation == TrimOperation.REMOVE_FOLLOWERS:

        st.markdown(
            "#### Engagement-Based Follower Trimming"
        )

        st.caption(
            "Identify follower removal candidates using "
            "observed engagement and relationship protections."
        )

    else:

        st.markdown(
            "#### Relationship-Based Following Trimming"
        )

        st.caption(
            "Identify unfollow candidates using relationship "
            "membership, connection age and account protections."
        )

    st.info(
        "Preview only. No Instagram relationships "
        "or saved review decisions are modified."
    )

    try:

        policy = render_trimming_parameters(
            operation,
            prefix,
        )

        if policy is None:
            return

        evaluated = generate_trimming_preview(
            policy
        )

        ranked = rank_trim_candidates(
            evaluated,
            policy=policy,
        )

    except Exception as exc:

        st.error(
            f"Unable to generate trimming preview: {exc}"
        )

        return

    render_trimming_analytics(
        evaluated,
        policy,
        prefix,
    )

    columns = get_directory_columns(operation)

    has_candidates = render_candidate_directory(
        ranked,
        columns,
        prefix,
    )

    if not has_candidates:
        return

    render_proposed_batch(
        evaluated,
        ranked,
        policy,
        columns,
        prefix,
    )
