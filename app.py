
import streamlit as st
import plotly.graph_objects as go

from src.dashboard_data import (
    load_audience,
    calculate_metrics,
)

from src.classification_policy import ClassificationPolicy

from src.curation import (
    CurationStatus,
    classify_audience,
    calculate_curation_metrics,
)

from src.whitelist import (
    add_to_whitelist,
    remove_from_whitelist,
    get_whitelisted_accounts,
)

from src.review import (
    ReviewDecision,
    save_review_decision,
    reset_review_decision,
)

from src.review_analytics import (
    get_review_queue,
    calculate_review_metrics,
)

from threading import Lock

from src.refresh import refresh_audience

from src.instagram_client import (
    authenticate_existing_session,
)


# --------------------------------------------------
# Application configuration
# --------------------------------------------------

st.set_page_config(
    page_title="Audience Curation",
    page_icon="\U0001F3A7",
    layout="wide",
)


NEON_MAGENTA = "#D946EF"
ELECTRIC_CYAN = "#22D3EE"
ACID_LIME = "#A3E635"
NEUTRAL_GRAY = "#A1A1AA"

NEON_PALETTE = [
    NEON_MAGENTA,
    ELECTRIC_CYAN,
    ACID_LIME,
]


RELATIONSHIP_LABELS = {
    "MUTUAL": "Mutual",
    "FOLLOWER_ONLY": "Follower Only",
    "FOLLOWING_ONLY": "Following Only",
}


ENGAGEMENT_LABELS = {
    "ENGAGEMENT_OBSERVED": "Observed",
    "NO_ENGAGEMENT_OBSERVED": "Not Observed",
    "IDENTITY_UNRESOLVED": "Unknown",
}


CURATION_LABELS = {
    "ENGAGED": "Engaged",
    "REVIEW_CANDIDATE": "Review Candidate",
    "PROTECTED": "Protected",
    "UNKNOWN": "Unknown",
}

REVIEW_LABELS = {
    "PENDING": "Pending Review",
    "KEEP": "Keep Account",
    "REMOVE_CANDIDATE": "Consider Removal",
    "DEFERRED": "Review Later",
}

# --------------------------------------------------
# Visualization utilities
# --------------------------------------------------

def create_donut_chart(
        labels,
        values,
        colors,
        center_label,
):

    total = sum(values)

    fig = go.Figure(
        data=[
            go.Pie(
                labels=labels,
                values=values,
                hole=0.72,
                sort=False,
                direction="clockwise",
                marker=dict(
                    colors=colors,
                    line=dict(
                        color="#101014",
                        width=2,
                    ),
                ),
                textinfo="none",
                hovertemplate=(
                    "%{label}<br>"
                    "Accounts: %{value:,}<br>"
                    "Percentage: %{percent}"
                    "<extra></extra>"
                ),
            )
        ]
    )

    fig.update_layout(
        height=320,
        margin=dict(
            t=20,
            b=20,
            l=10,
            r=10,
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(
            color="#E8E8ED",
        ),
        showlegend=True,
        legend=dict(
            orientation="h",
            x=0.5,
            xanchor="center",
            y=-0.1,
            yanchor="top",
        ),
        annotations=[
            dict(
                text=(
                    f"<b>{total:,}</b>"
                    f"<br><span style='font-size:12px'>"
                    f"{center_label}</span>"
                ),
                x=0.5,
                y=0.5,
                font=dict(size=26),
                showarrow=False,
            )
        ],
    )

    return fig


# --------------------------------------------------
# Data loading
# --------------------------------------------------

@st.cache_data(ttl=60)
def get_audience(lookback_days):

    return load_audience(lookback_days)

@st.cache_resource
def get_refresh_lock():

    return Lock()
# --------------------------------------------------
# Audience overview
# --------------------------------------------------

def render_audience_overview(df, selected_period):

    metrics = calculate_metrics(df)

    st.subheader("Audience Overview")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Followers",
        metrics["followers"],
    )

    col2.metric(
        "Following",
        metrics["following"],
    )

    col3.metric(
        "Mutual Connections",
        metrics["mutual"],
    )

    col4.metric(
        "Unique Accounts",
        metrics["total_accounts"],
    )

    st.divider()

    st.subheader("Engagement Insights")

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Engagement Observed",
        metrics["engaged_followers"],
    )

    col2.metric(
        "No Engagement Observed",
        metrics["no_engagement_observed"],
    )

    col3.metric(
        "Unknown",
        metrics["unresolved_followers"],
    )

    st.caption(
        f"{selected_period}. "
        "Based on collected engagement data. "
        "No observed engagement does not establish inactivity."
    )

    st.divider()

    st.subheader("Audience Composition")

    chart_col1, chart_col2 = st.columns(2)

    with chart_col1:

        st.markdown("**Relationship Distribution**")

        relationship_chart = create_donut_chart(
            labels=[
                "Mutual",
                "Followers Only",
                "Following Only",
            ],
            values=[
                metrics["mutual"],
                metrics["followers"] - metrics["mutual"],
                metrics["following"] - metrics["mutual"],
                ],
            colors=NEON_PALETTE,
            center_label="Accounts",
        )

        st.plotly_chart(
            relationship_chart,
            width="stretch",
            key="relationship_chart",
            config={"displayModeBar": False},
        )

    with chart_col2:

        st.markdown("**Follower Engagement**")

        engagement_chart = create_donut_chart(
            labels=[
                "Observed",
                "Not Observed",
                "Unknown",
            ],
            values=[
                metrics["engaged_followers"],
                metrics["no_engagement_observed"],
                metrics["unresolved_followers"],
            ],
            colors=[
                ACID_LIME,
                ELECTRIC_CYAN,
                NEUTRAL_GRAY,
            ],
            center_label="Followers",
        )

        st.plotly_chart(
            engagement_chart,
            width="stretch",
            key="engagement_chart",
            config={"displayModeBar": False},
        )

    st.caption(
        f"Engagement period: {selected_period}. "
        "Based on available collected evidence."
    )

    st.divider()

    render_audience_directory(df)


# --------------------------------------------------
# Audience directory
# --------------------------------------------------

def render_audience_directory(df):

    st.subheader("Explore Your Audience")

    col1, col2, col3 = st.columns(3)

    with col1:

        relationship = st.selectbox(
            "Relationship",
            [
                "All Accounts",
                "Followers",
                "Following",
                "Mutual Connections",
                "Followers Only",
                "Following Only",
            ],
            key="overview_relationship",
        )

    with col2:

        engagement = st.selectbox(
            "Engagement",
            [
                "All",
                "Engagement Observed",
                "No Engagement Observed",
                "Unknown",
            ],
            key="overview_engagement",
        )

    with col3:

        search = st.text_input(
            "Search username",
            placeholder="Enter a username...",
            key="overview_search",
        )

    filtered = df.copy()

    if relationship == "Followers":

        filtered = filtered[
            filtered["is_follower"] == 1
            ]

    elif relationship == "Following":

        filtered = filtered[
            filtered["is_following"] == 1
            ]

    elif relationship == "Mutual Connections":

        filtered = filtered[
            filtered["is_mutual"] == 1
            ]

    elif relationship == "Followers Only":

        filtered = filtered[
            filtered["relationship_status"] == "FOLLOWER_ONLY"
            ]

    elif relationship == "Following Only":

        filtered = filtered[
            filtered["relationship_status"] == "FOLLOWING_ONLY"
            ]

    engagement_mapping = {
        "Engagement Observed": "ENGAGEMENT_OBSERVED",
        "No Engagement Observed": "NO_ENGAGEMENT_OBSERVED",
        "Unknown": "IDENTITY_UNRESOLVED",
    }

    if engagement != "All":

        filtered = filtered[
            filtered["engagement_evidence_status"]
            == engagement_mapping[engagement]
            ]

    if search.strip():

        filtered = filtered[
            filtered["username"].str.contains(
                search.strip(),
                case=False,
                regex=False,
                na=False,
            )
        ]

    display = filtered[
        [
            "username",
            "relationship_status",
            "total_engagements",
            "post_likes",
            "post_comments",
            "story_likes",
            "engagement_evidence_status",
        ]
    ].copy()

    display["relationship_status"] = (
        display["relationship_status"]
        .replace(RELATIONSHIP_LABELS)
    )

    display["engagement_evidence_status"] = (
        display["engagement_evidence_status"]
        .replace(ENGAGEMENT_LABELS)
    )

    display = display.rename(columns={
        "username": "Username",
        "relationship_status": "Relationship",
        "total_engagements": "Engagements",
        "post_likes": "Post Likes",
        "post_comments": "Comments",
        "story_likes": "Story Likes",
        "engagement_evidence_status": "Engagement Status",
    })

    st.caption(
        f"Showing {len(display):,} of {len(df):,} accounts"
    )

    st.dataframe(
        display,
        hide_index=True,
        width="stretch",
        height=500,
    )


# --------------------------------------------------
# Curation Studio
# --------------------------------------------------

def render_whitelist_management(classified):

    st.subheader("Manage Protected Accounts")

    st.caption(
        "Explicitly protect accounts you want to retain, "
        "regardless of their engagement history."
    )

    message = st.session_state.pop(
        "whitelist_message", None
    )

    if message:
        st.success(message)

    # Only resolved followers observed in the latest snapshot
    eligible = classified[
        (classified["identity_status"] == "MATCHED")
        & (classified["in_latest_snapshot"] == 1)
        & (classified["user_id"].notna())
        ].copy()

    eligible = eligible.sort_values("username")

    account_options = {
        str(row["user_id"]): row["username"]
        for _, row in eligible.iterrows()
    }

    with st.expander(
            "Manage Whitelist",
            expanded=False,
    ):

        selected_id = st.selectbox(
            "Select an account",
            options=list(account_options.keys()),
            format_func=lambda user_id: (
                account_options[user_id]
            ),
            index=None,
            placeholder="Search or select a username...",
            key="whitelist_account_selector",
        )

        if selected_id is not None:

            account = eligible[
                eligible["user_id"].astype(str)
                == selected_id
                ].iloc[0]

            username = account["username"]

            is_whitelisted = (
                    account["is_whitelisted"] == 1
            )

            col1, col2, col3 = st.columns(3)

            col1.metric(
                "Account",
                username,
            )

            col2.metric(
                "Observed Engagements",
                int(account["total_engagements"]),
            )

            col3.metric(
                "Classification",
                CURATION_LABELS[
                    account["curation_status"]
                ],
            )

            st.caption(
                f"Reason: {account['curation_reason']}"
            )

            if not is_whitelisted:

                if st.button(
                        "Add to Whitelist",
                        type="primary",
                        key="add_whitelist_button",
                ):

                    try:

                        add_to_whitelist(selected_id)

                    except Exception as exc:

                        st.error(
                            f"Unable to update whitelist: {exc}"
                        )

                    else:

                        st.session_state["whitelist_message"] = (
                            f"@{username} added to whitelist."
                        )

                        get_audience.clear()
                        st.rerun()

            else:

                st.info(
                    "This account is explicitly whitelisted."
                )

        st.divider()

        # Persistent whitelist directory

        st.markdown("**Whitelisted Accounts**")

        try:

            accounts = get_whitelisted_accounts()

        except Exception as exc:

            st.error(
                f"Unable to retrieve whitelist: {exc}"
            )

            return

        st.caption(
            f"{len(accounts):,} explicitly protected accounts"
        )

        if not accounts:

            st.info("Your whitelist is currently empty.")

        else:

            whitelist_options = {
                str(account["user_id"]): account["username"]
                for account in accounts
            }

            st.dataframe(
                [
                    {
                        "Username": account["username"],
                        "User ID": account["user_id"],
                    }
                    for account in accounts
                ],
                hide_index=True,
                width="stretch",
            )

            remove_id = st.selectbox(
                "Select account to remove from whitelist",
                options=list(whitelist_options.keys()),
                format_func=lambda user_id: (
                    whitelist_options[user_id]
                ),
                index=None,
                placeholder="Select a protected account...",
                key="whitelist_remove_selector",
            )

            if st.button(
                    "Remove from Whitelist",
                    disabled=remove_id is None,
                    key="remove_whitelist_button",
            ):

                try:

                    remove_from_whitelist(remove_id)

                except Exception as exc:

                    st.error(
                        f"Unable to update whitelist: {exc}"
                    )

                else:

                    username = whitelist_options[remove_id]

                    st.session_state["whitelist_message"] = (
                        f"@{username} removed from whitelist."
                    )

                    get_audience.clear()
                    st.rerun()

        st.caption(
            "Whitelist changes are stored locally. "
            "No Instagram relationships are modified."
        )

def get_curation_policy(lookback_days):

    return ClassificationPolicy(
        lookback_days=lookback_days,

        new_follower_grace_days=int(
            st.session_state.get("grace_days", 14)
        ),

        protect_mutual_relationships=(
            st.session_state.get(
                "protect_mutuals", True
            )
        ),

        protect_whitelisted_accounts=(
            st.session_state.get(
                "protect_whitelist", True
            )
        ),
    )

def render_curation_studio(df, lookback_days):

    st.subheader("Curation Studio")

    st.caption(
        "Review your audience and make intentional "
        "decisions about your connections."
    )

    if lookback_days is None:

        st.info(
            "Select a specific engagement period in "
            "the sidebar to use the Curation Studio."
        )

        return

    # Protection preferences

    with st.expander(
            "Curation Preferences",
            expanded=True,
    ):

        col1, col2 = st.columns(2)

        with col1:

            protect_mutuals = st.checkbox(
                "Protect mutual connections",
                value=True,
                key="protect_mutuals",
            )

            protect_whitelist = st.checkbox(
                "Protect whitelisted accounts",
                value=True,
                key="protect_whitelist",
            )

        with col2:

            grace_days = st.number_input(
                "New follower grace period (days)",
                min_value=0,
                max_value=365,
                value=14,
                step=1,
                key="grace_days",
            )

            st.caption(
                "Unresolved identities and accounts "
                "not verified in the latest snapshot "
                "are always excluded from review eligibility."
            )

    policy = get_curation_policy(lookback_days)

    classified = classify_audience(
        df,
        policy=policy,
    )

    metrics = calculate_curation_metrics(
        classified
    )

    st.divider()

    # Curation metrics

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Review Candidates",
        metrics["review_candidates"],
    )

    col2.metric(
        "Protected",
        metrics["protected"],
    )

    col3.metric(
        "Engaged (Unprotected)",
        metrics["engaged"],
    )

    col4.metric(
        "Unknown",
        metrics["unknown"],
    )

    st.caption(
        "Audience Curation | Local workspace | Manual review"
    )

    # Curation visualization

    chart_col, info_col = st.columns([3, 2])

    with chart_col:

        st.markdown("**Curation Distribution**")

        curation_chart = create_donut_chart(
            labels=[
                "Review Candidates",
                "Protected",
                "Engaged (Unprotected)",
                "Unknown",
            ],
            values=[
                metrics["review_candidates"],
                metrics["protected"],
                metrics["engaged"],
                metrics["unknown"],
            ],
            colors=[
                ELECTRIC_CYAN,
                NEON_MAGENTA,
                ACID_LIME,
                NEUTRAL_GRAY,
            ],
            center_label="Followers",
        )

        st.plotly_chart(
            curation_chart,
            width="stretch",
            key="curation_chart",
            config={"displayModeBar": False},
        )

    with info_col:

        st.markdown("**Understanding Your Results**")

        st.markdown(
            "**Review Candidate**  \n"
            "No engagement observed within the selected "
            "period and no applicable protection rule."
        )

        st.markdown(
            "**Protected**  \n"
            "Excluded from review by your preferences."
        )

        st.markdown(
            "**Engaged**  \n"
            "Observed engagement without an overriding "
            "protection rule."
        )

        st.markdown(
            "**Unknown**  \n"
            "Insufficient identity, membership, date "
            "or engagement evidence."
        )

    st.divider()

    st.info(
        "Review candidates are not confirmed inactive accounts. "
        "Historical engagement collection is incomplete. "
        "Manual review is required before taking any action."
    )

    # Whitelist management

    render_whitelist_management(classified)

    st.divider()

    # Review directory

    st.subheader("Review Directory")

    col1, col2 = st.columns(2)

    status_options = {
        "Review Candidates": CurationStatus.REVIEW_CANDIDATE.value,
        "All Followers": None,
        "Protected": CurationStatus.PROTECTED.value,
        "Engaged": CurationStatus.ENGAGED.value,
        "Unknown": CurationStatus.UNKNOWN.value,
    }

    with col1:

        selected_status = st.selectbox(
            "Classification",
            list(status_options.keys()),
            key="curation_status_filter",
        )

    with col2:

        search = st.text_input(
            "Search username",
            placeholder="Enter a username...",
            key="curation_search",
        )

    filtered = classified.copy()

    status = status_options[selected_status]

    if status is not None:

        filtered = filtered[
            filtered["curation_status"] == status
            ]

    if search.strip():

        filtered = filtered[
            filtered["username"].str.contains(
                search.strip(),
                case=False,
                regex=False,
                na=False,
            )
        ]

    display = filtered[
        [
            "username",
            "relationship_status",
            "follower_since",
            "total_engagements",
            "post_likes",
            "post_comments",
            "story_likes",
            "curation_status",
            "curation_reason",
        ]
    ].copy()

    display["relationship_status"] = (
        display["relationship_status"]
        .replace(RELATIONSHIP_LABELS)
    )

    display["curation_status"] = (
        display["curation_status"]
        .replace(CURATION_LABELS)
    )

    display = display.rename(columns={
        "username": "Username",
        "relationship_status": "Relationship",
        "follower_since": "Follower Since",
        "total_engagements": "Engagements",
        "post_likes": "Post Likes",
        "post_comments": "Comments",
        "story_likes": "Story Likes",
        "curation_status": "Classification",
        "curation_reason": "Reason",
    })

    st.caption(
        f"Showing {len(display):,} "
        f"of {len(classified):,} followers"
    )

    st.dataframe(
        display,
        hide_index=True,
        width="stretch",
        height=500,
    )

    # Export filtered review data

    csv_data = display.to_csv(
        index=False
    ).encode("utf-8-sig")

    st.download_button(
        label="Export Filtered Accounts (CSV)",
        data=csv_data,
        file_name=f"audience_curation_{lookback_days}d.csv",
        mime="text/csv",
        disabled=display.empty,
        key="curation_export",
    )

    st.caption(
        "Exports contain account information. "
        "Keep downloaded files private."
    )


# --------------------------------------------------
# Main application
# --------------------------------------------------
def render_review_studio(df, lookback_days):

    st.subheader("Audience Review Studio")

    st.caption(
        "Intentionally curate your audience, "
        "one connection at a time."
    )

    if lookback_days is None:

        st.info(
            "Select a specific engagement period "
            "to begin reviewing accounts."
        )

        return

    message = st.session_state.pop(
        "review_message", None
    )

    if message:
        st.success(message)

    # Apply the shared curation policy.

    policy = get_curation_policy(lookback_days)

    classified = classify_audience(
        df,
        policy=policy,
    )

    queue = get_review_queue(classified)

    metrics = calculate_review_metrics(classified)

    # Review progress metrics.

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Pending Review",
        metrics["pending"],
    )

    col2.metric(
        "Keep",
        metrics["keep"],
    )

    col3.metric(
        "Consider Removal",
        metrics["remove_candidates"],
    )

    col4.metric(
        "Deferred",
        metrics["deferred"],
    )

    st.progress(
        metrics["progress_pct"] / 100,
        text=(
            f'{metrics["reviewed"]} of '
            f'{metrics["total_candidates"]} '
            f'completed reviews '
            f'({metrics["progress_pct"]:.1f}%)'
        ),
        )

    st.caption(
        "Deferred accounts remain incomplete "
        "until a final review decision is made."
    )

    st.divider()

    # Review queue filtering.

    st.subheader("Review Queue")

    filter_options = {
        "Pending Review": "PENDING",
        "Keep": "KEEP",
        "Consider Removal": "REMOVE_CANDIDATE",
        "Deferred": "DEFERRED",
        "All Review Candidates": None,
    }

    filter_col, search_col = st.columns(2)

    with filter_col:

        selected_filter = st.selectbox(
            "Review status",
            list(filter_options.keys()),
            key="review_status_filter",
        )

    with search_col:

        search = st.text_input(
            "Search username",
            key="review_username_search",
        )

    filtered = queue.copy()

    decision_filter = filter_options[
        selected_filter
    ]

    if decision_filter is not None:

        filtered = filtered[
            filtered["review_decision"]
            == decision_filter
            ]

    if search:

        filtered = filtered[
            filtered["username"].str.contains(
                search,
                case=False,
                regex=False,
                na=False,
            )
        ]

    filtered = filtered.sort_values("username")

    st.caption(
        f"{len(filtered):,} matching accounts"
    )

    if filtered.empty:

        st.info(
            "No accounts match the current "
            "review filters."
        )

        return

    # Account selection.

    account_options = {
        str(row["user_id"]): row["username"]
        for _, row in filtered.iterrows()
    }

    account_ids = list(account_options.keys())

    selected_id = st.selectbox(
        "Select account",
        options=account_ids,
        format_func=lambda user_id: (
            account_options[user_id]
        ),
        key="review_account_selector",
    )

    account = filtered[
        filtered["user_id"].astype(str)
        == selected_id
        ].iloc[0]

    username = account["username"]

    st.divider()

    # Individual account review.

    st.subheader(f"@{username}")

    st.link_button(
        "Open Instagram Profile",
        f"https://www.instagram.com/{username}/",
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Observed Engagements",
        int(account["total_engagements"]),
    )

    col2.metric(
        "Post Likes",
        int(account["post_likes"]),
    )

    col3.metric(
        "Story Likes",
        int(account["story_likes"]),
    )

    st.caption(
        f'Follower since: {account["follower_since"]}'
    )

    st.caption(
        f'Classification: {account["curation_reason"]}'
    )

    st.info(
        "No observed engagement does not "
        "necessarily establish inactivity."
    )

    # Persistent review form.

    decision_values = [
        decision.value
        for decision in ReviewDecision
    ]

    current_decision = account["review_decision"]

    with st.form(
            key=f"review_form_{selected_id}"
    ):

        selected_decision = st.radio(
            "Review decision",
            options=decision_values,

            index=decision_values.index(
                current_decision
            ),

            format_func=lambda value: (
                REVIEW_LABELS[value]
            ),
        )

        notes = st.text_area(
            "Optional review notes",
            value=account["review_notes"],
            placeholder=(
                "Add context for your decision..."
            ),
        )

        submitted = st.form_submit_button(
            "Save Review Decision",
            type="primary",
        )

    if submitted:

        try:

            save_review_decision(
                user_id=selected_id,
                decision=selected_decision,
                notes=notes,
            )

        except Exception as exc:

            st.error(
                f"Unable to save decision: {exc}"
            )

        else:

            st.session_state["review_message"] = (
                f"Saved review for @{username}: "
                f"{REVIEW_LABELS[selected_decision]}"
            )

            get_audience.clear()

            st.rerun()

    # Reset a previously saved decision.

    if account["review_created_at"] is not None:

        if st.button(
                "Reset to Pending",
                key=f"reset_review_{selected_id}",
        ):

            try:

                reset_review_decision(selected_id)

            except Exception as exc:

                st.error(
                    f"Unable to reset decision: {exc}"
                )

            else:

                st.session_state[
                    "review_message"
                ] = (
                    f"Reset @{username} "
                    "to pending review."
                )

                get_audience.clear()

                st.rerun()

    st.caption(
        "Review decisions are stored locally. "
        "No Instagram relationships are modified."
    )

def render_refresh_controls():

    st.sidebar.divider()

    st.sidebar.header("Data Management")

    st.sidebar.caption(
        "Refresh audience observations and "
        "available engagement data."
    )

    stages = [
        "Prerequisite validation",
        "Authentication",
        "Follower snapshot",
        "Media ingestion",
        "Post engagement",
        "Story engagement",
        "Identity resolution",
        "Database validation",
    ]

    with st.sidebar.expander(
            "Refresh Configuration",
            expanded=False,
    ):

        follower_limit = st.number_input(
            "Follower limit",
            min_value=1,
            value=800,
            step=50,
            key="refresh_follower_limit",
        )

        post_limit = st.number_input(
            "Recent posts",
            min_value=1,
            value=5,
            step=1,
            key="refresh_post_limit",
        )

        engagement_limit = st.number_input(
            "Posts for engagement",
            min_value=1,
            value=3,
            step=1,
            key="refresh_engagement_limit",
        )

    st.sidebar.caption(
        "A refresh contacts Instagram using "
        "your existing saved session."
    )

    refresh_requested = st.sidebar.button(
        "Refresh Audience",
        type="primary",
        width="stretch",
        key="refresh_audience_button",
    )

    if refresh_requested:

        lock = get_refresh_lock()

        acquired = lock.acquire(
            blocking=False
        )

        if not acquired:

            st.sidebar.warning(
                "An audience refresh is "
                "already running."
            )

            return

        try:

            progress_bar = st.sidebar.progress(
                0.0,
                text="Starting refresh...",
            )

            status_container = st.sidebar.empty()

            stage_results = {}

            def update_progress(
                    stage,
                    status,
                    elapsed,
            ):

                stage_results[stage] = {
                    "status": status,
                    "elapsed": elapsed,
                }

                completed = sum(
                    result["status"] == "SUCCESS"
                    for result in stage_results.values()
                )

                progress_bar.progress(
                    completed / len(stages),
                    text=f"{stage}: {status}",
                    )

                lines = []

                for stage_name in stages:

                    result = stage_results.get(
                        stage_name
                    )

                    if result is None:

                        lines.append(
                            f"- {stage_name}: Waiting"
                        )

                    elif result["status"] == "RUNNING":

                        lines.append(
                            f"- {stage_name}: Running"
                        )

                    elif result["status"] == "SUCCESS":

                        lines.append(
                            f'- {stage_name}: Complete '
                            f'({result["elapsed"]:.2f}s)'
                        )

                    else:

                        lines.append(
                            f"- {stage_name}: Failed"
                        )

                status_container.markdown(
                    "\n".join(lines)
                )

            results = refresh_audience(
                followers=int(follower_limit),
                posts=int(post_limit),
                engagement_posts=int(
                    engagement_limit
                ),
                progress_callback=update_progress,
                authentication_provider=(
                    authenticate_existing_session
                ),
            )

            st.session_state[
                "last_refresh_results"
            ] = results

            st.session_state[
                "last_refresh_status"
            ] = "SUCCESS"

            st.session_state.pop(
                "last_refresh_error",
                None,
            )

        except Exception as exc:

            st.session_state[
                "last_refresh_status"
            ] = "FAILED"

            st.session_state[
                "last_refresh_error"
            ] = str(exc)

        finally:

            get_audience.clear()

            lock.release()

        st.rerun()

    # Display the latest refresh outcome.

    refresh_status = st.session_state.get(
        "last_refresh_status"
    )

    if refresh_status == "SUCCESS":

        st.sidebar.success(
            "Audience refresh completed."
        )

        results = st.session_state.get(
            "last_refresh_results",
            {},
        )

        with st.sidebar.expander(
                "Last Refresh Summary",
                expanded=True,
        ):

            st.metric(
                "Execution Time",
                f'{results["duration_seconds"]:.2f}s',
            )

            st.metric(
                "Followers Retrieved",
                results["followers_retrieved"],
            )

            st.metric(
                "Posts Retrieved",
                results["posts_retrieved"],
            )

            st.metric(
                "Post Engagements Retrieved",
                results[
                    "post_engagements_retrieved"
                ],
            )

            st.metric(
                "Story Engagements Retrieved",
                results[
                    "story_engagements_retrieved"
                ],
            )

    elif refresh_status == "FAILED":

        st.sidebar.error(
            "Audience refresh failed."
        )

        st.sidebar.caption(
            st.session_state.get(
                "last_refresh_error",
                "Unknown error",
            )
        )

        st.sidebar.warning(
            "Previously completed stages may "
            "have committed data. Inspect the "
            "failure before attempting another "
            "refresh."
        )

    st.sidebar.caption(
        "Refresh operations do not modify "
        "Instagram relationships."
    )
def main():

    st.title("Audience Curation")

    st.caption(
        "Quality of connection over quantity."
    )

    st.sidebar.header("Audience Preferences")

    lookback_options = {
        "Last 30 days": 30,
        "Last 60 days": 60,
        "Last 90 days": 90,
        "Last 180 days": 180,
        "All collected engagement": None,
    }

    selected_period = st.sidebar.selectbox(
        "Engagement period",
        list(lookback_options.keys()),
        index=2,
    )

    lookback_days = lookback_options[
        selected_period
    ]

    st.sidebar.divider()

    st.sidebar.caption(
        "Quality of connection over quantity."
    )

    st.sidebar.info(
        "Engagement dates are approximate when "
        "exact timestamps are unavailable. "
        "Historical collection is incomplete."
    )

    if st.sidebar.button(
            "Reload Local Data"
    ):

        get_audience.clear()

    render_refresh_controls()

    try:

        df = get_audience(lookback_days)

    except Exception as exc:

        st.error(
            f"Unable to load audience data: {exc}"
        )

        st.stop()

    if df.empty:

        st.info(
            "No audience data is available."
        )

        st.stop()

    overview_tab, curation_tab, review_tab = st.tabs(
        [
            "Audience Overview",
            "Curation Studio",
            "Review Studio",
        ]
    )

    with overview_tab:

        render_audience_overview(
            df,
            selected_period,
        )

    with curation_tab:

        render_curation_studio(
            df,
            lookback_days,
        )

    with review_tab:

        render_review_studio(
            df,
            lookback_days,
        )

    st.divider()

    st.caption(
        "Audience Curation | Local workspace | Read-only"
    )


if __name__ == "__main__":

    main()
