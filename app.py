import streamlit as st
import plotly.graph_objects as go
import pandas as pd

from src.dashboard_data import (
    load_audience,
    calculate_metrics,
    load_latest_snapshot,
    load_unified_audience,
    calculate_unified_metrics,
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

from src.relationship_management import (
    get_removal_candidates,
    get_eligible_candidates,
    calculate_relationship_metrics,
)

from src.action_validation import (
    validate_candidate,
    validate_action,
    validate_snapshot_freshness,
    MAX_SNAPSHOT_AGE_HOURS,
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
    "MUTUAL": "Mutual Connection",
    "FOLLOWER_ONLY": "Follower Only",
    "FOLLOWING_ONLY": "Following Only",
    "FOLLOWER_RELATIONSHIP_UNKNOWN": (
        "Follower - Relationship Unknown"
    )
}

RELATIONSHIP_SOURCE_LABELS = {
    "EXPORT_AND_LIVE": "Export + Live",
    "EXPORT_ONLY": "Export Only",
    "LIVE_ONLY": "Live Only",
}

MEMBERSHIP_LABELS = {
    "OBSERVED": "Observed",
    "UNVERIFIED": "Unverified",
    "NOT_OBSERVED": "Not Observed",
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

def render_snapshot_coverage():
    st.subheader("Snapshot Coverage")
    for col, direction in zip(st.columns(2), ("followers", "following")):
        with col:
            st.markdown(f"**{direction.title()}**")
            try:
                snapshot = load_latest_snapshot(direction)
            except Exception as exc:
                st.warning(f"Unable to load snapshot: {exc}")
                continue
            if snapshot is None:
                st.info("No snapshot available.")
                continue
            coverage = snapshot["coverage_pct"]
            retrieved = snapshot["retrieved_count"]
            expected = snapshot["expected_count"]
            st.metric("Reported coverage", f"{coverage:.2f}%" if coverage is not None else "Unknown")
            st.caption(f"Retrieved: {retrieved:,} | Expected: {expected if expected is not None else 'Unknown'}")
            if coverage is not None:
                st.progress(min(max(coverage / 100, 0.0), 1.0))
            st.caption(f'Snapshot #{snapshot["snapshot_id"]} | Completed (UTC): {snapshot["completed_at"]}')
            st.caption("Complete" if snapshot["is_complete"] else "Partial — completeness not established, even at 100% reported coverage.")
    st.caption("Snapshots may have been collected at different times. Absence from a partial snapshot does not establish absence of a relationship.")


def render_audience_overview(df, selected_period):
    st.subheader("Audience Overview")
    try:
        unified = load_unified_audience()
        metrics = calculate_unified_metrics(unified)
    except Exception as exc:
        st.error(f"Unable to load unified relationships: {exc}")
        return

    st.caption("Relationship counts reflect the latest usable snapshots, not a real-time account query.")
    for col, label, key in zip(st.columns(4),
                               ("Observed Followers", "Observed Following", "Observed Mutuals", "Unique Observed Accounts"),
                               ("observed_followers", "observed_following", "observed_mutual", "unique_live_accounts")):
        col.metric(label, f"{metrics[key]:,}")

    st.divider()
    left, right = st.columns(2)
    with left:
        st.markdown("**Live Relationship Distribution**")
        st.plotly_chart(create_donut_chart(
            ["Follower-only observed", "Mutual observed", "Following-only observed"],
            [metrics["observed_follower_only"], metrics["observed_mutual"], metrics["observed_following_only"]],
            [NEON_MAGENTA, ACID_LIME, ELECTRIC_CYAN], "Observed accounts"),
            width="stretch", key="unified_relationship_chart", config={"displayModeBar": False})
        st.caption("Only observed in one direction does not mean confirmed absent in the other.")
    with right:
        st.markdown("**Source Reconciliation**")
        st.plotly_chart(create_donut_chart(
            ["Export + Live", "Export Only", "Live Only"],
            [metrics["export_and_live"], metrics["export_only"], metrics["live_only"]],
            [ELECTRIC_CYAN, NEUTRAL_GRAY, NEON_MAGENTA], "Audience records"),
            width="stretch", key="unified_source_chart", config={"displayModeBar": False})
        st.caption(f'{metrics["unresolved_identities"]:,} unresolved identities; {metrics["not_observed"]:,} records not observed in either latest snapshot.')

    st.divider()
    render_snapshot_coverage()
    st.divider()
    st.subheader("Engagement Insights")
    legacy = calculate_metrics(df)
    for col, label, key in zip(st.columns(3),
                               ("Engagement Observed", "No Engagement Observed", "Identity Unresolved"),
                               ("engaged_followers", "no_engagement_observed", "unresolved_followers")):
        col.metric(label, f"{legacy[key]:,}")
    st.caption(f'{selected_period} | Existing follower curation dataset ({legacy["followers"]:,} follower records). No observed engagement does not establish inactivity.')
    st.divider()
    render_audience_directory(unified, df)


def render_audience_directory(unified, engagement_df):
    st.subheader("Explore Your Audience")
    # Join only resolved stable IDs; never match missing IDs or usernames.
    engagement_columns = ["user_id", "total_engagements", "post_likes", "post_comments", "story_likes", "engagement_evidence_status"]
    evidence = engagement_df.loc[engagement_df["user_id"].notna() & engagement_df["identity_status"].eq("MATCHED"), engagement_columns]
    if evidence["user_id"].duplicated().any():
        st.warning("Engagement directory join skipped: duplicate stable identities in the existing dataset.")
        evidence = evidence.iloc[0:0]
    directory = unified.merge(evidence, on="user_id", how="left", validate="many_to_one")
    directory["engagement_evidence_status"] = directory["engagement_evidence_status"].fillna("NOT_AVAILABLE")
    directory.loc[directory["identity_status"].ne("MATCHED"), "engagement_evidence_status"] = "IDENTITY_UNRESOLVED"
    relationship_options = {
        "All Accounts": None,
        "Observed Followers": ("in_latest_follower_snapshot", 1),
        "Observed Following": ("in_latest_following_snapshot", 1),
        "Observed Mutuals": ("live_relationship_status", "MUTUAL_OBSERVED"),
        "Follower-only observed": ("live_relationship_status", "FOLLOWER_ONLY_OBSERVED"),
        "Following-only observed": ("live_relationship_status", "FOLLOWING_ONLY_OBSERVED"),
        "Not observed in either snapshot": ("live_relationship_status", "NOT_OBSERVED"),
    }
    membership_options = {"All": None, "Observed": "OBSERVED", "Unverified": "UNVERIFIED", "Unknown": "UNKNOWN", "Confirmed absent": "CONFIRMED_ABSENT"}
    source_options = {"All Sources": None, **{v: k for k, v in RELATIONSHIP_SOURCE_LABELS.items()}}
    engagement_options = {"All": None, "Engagement observed": "ENGAGEMENT_OBSERVED", "No engagement observed": "NO_ENGAGEMENT_OBSERVED", "Identity unresolved": "IDENTITY_UNRESOLVED", "Not available": "NOT_AVAILABLE"}
    left, right = st.columns(2)
    with left:
        relationship = st.selectbox("Relationship", list(relationship_options), key="unified_relationship_filter")
        follower = st.selectbox("Follower membership", list(membership_options), key="unified_follower_filter")
        engagement = st.selectbox("Engagement", list(engagement_options), key="unified_engagement_filter")
    with right:
        source = st.selectbox("Data Source", list(source_options), key="unified_source_filter")
        following = st.selectbox("Following membership", list(membership_options), key="unified_following_filter")
        search = st.text_input("Search username", key="unified_username_search")
    filtered = directory.copy()
    rule = relationship_options[relationship]
    if rule is not None:
        filtered = filtered[filtered[rule[0]].eq(rule[1])]
    for column, value in (("follower_membership_status", membership_options[follower]), ("following_membership_status", membership_options[following]), ("relationship_source", source_options[source]), ("engagement_evidence_status", engagement_options[engagement])):
        if value is not None:
            filtered = filtered[filtered[column].eq(value)]
    if search.strip():
        filtered = filtered[filtered["username"].str.contains(search.strip(), case=False, regex=False, na=False)]
    columns = {"username": "Username", "live_relationship_status": "Live Relationship", "relationship_source": "Source", "follower_membership_status": "Follower Membership", "following_membership_status": "Following Membership", "is_follower_whitelisted": "Follower Whitelist", "is_following_whitelisted": "Following Whitelist", "total_engagements": "Engagements", "post_likes": "Post Likes", "post_comments": "Comments", "story_likes": "Story Likes", "engagement_evidence_status": "Engagement Status"}
    display = filtered[list(columns)].copy()
    display["live_relationship_status"] = display["live_relationship_status"].replace({"MUTUAL_OBSERVED": "Mutual observed", "FOLLOWER_ONLY_OBSERVED": "Follower-only observed", "FOLLOWING_ONLY_OBSERVED": "Following-only observed", "NOT_OBSERVED": "Not observed"})
    display["relationship_source"] = display["relationship_source"].replace(RELATIONSHIP_SOURCE_LABELS)
    for column in ("follower_membership_status", "following_membership_status"):
        display[column] = display[column].replace({v: k for k, v in membership_options.items() if v is not None})
    for column in ("is_follower_whitelisted", "is_following_whitelisted"):
        display[column] = display[column].map({1: "Yes", 0: "No"}).fillna("Not available")
    display["engagement_evidence_status"] = display["engagement_evidence_status"].replace({**ENGAGEMENT_LABELS, "NOT_AVAILABLE": "Not available"})
    st.caption(f"Showing {len(display):,} of {len(directory):,} accounts. Engagement is joined from the existing dataset by stable ID; missing evidence stays unavailable.")
    st.dataframe(display.rename(columns=columns), hide_index=True, width="stretch", height=500)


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
        "Following snapshot",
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

        following_limit = st.number_input(
            "Following limit",
            min_value=1,
            value=1000,
            step=50,
            key="refresh_following_limit",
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
                following=int(following_limit),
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
                "Following Retrieved",
                results.get("following_retrieved", "Not available"),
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

def render_action_validation(candidates, policy):

    st.subheader("Individual Account Validation")

    st.caption(
        "Reevaluate an account against the latest "
        "local database records before proceeding "
        "with a relationship decision."
    )

    try:

        snapshot = load_latest_snapshot()

        freshness = validate_snapshot_freshness(
            snapshot
        )

    except Exception as exc:

        st.error(
            f"Unable to validate snapshot freshness: {exc}"
        )

        return

    if freshness.eligible:

        st.success(
            "Follower snapshot satisfies the "
            f"{MAX_SNAPSHOT_AGE_HOURS}-hour "
            "freshness requirement."
        )

    else:

        for reason in freshness.reasons:

            st.warning(reason)

        st.caption(
            "Refresh audience data before proceeding."
        )

    selectable = candidates[
        candidates["user_id"].notna()
    ].sort_values("username")

    if selectable.empty:

        st.info(
            "No candidates with resolved identities "
            "are available for individual validation."
        )

        return

    account_options = {
        str(row["user_id"]): row["username"]
        for _, row in selectable.iterrows()
    }

    selected_id = st.selectbox(
        "Select an account",
        options=list(account_options.keys()),
        format_func=lambda user_id: (
            account_options[user_id]
        ),
        index=None,
        placeholder="Choose a removal candidate...",
        key="action_validation_account",
    )

    if selected_id is None:
        return

    account = selectable[
        selectable["user_id"].astype(str)
        == selected_id
        ].iloc[0]

    st.markdown(
        f"### @{account['username']}"
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Observed Engagements",
        int(account["total_engagements"])
        if pd.notna(account["total_engagements"])
        else "Unknown",
    )

    col2.metric(
        "Membership",
        MEMBERSHIP_LABELS.get(
            account["membership_status"],
            account["membership_status"],
        ),
    )

    col3.metric(
        "Local Eligibility",
        account["action_eligibility"],
    )

    st.markdown("**Current review notes**")

    st.write(
        account["review_notes"]
        or "No review notes recorded."
    )

    st.link_button(
        "View Instagram Profile",
        f"https://www.instagram.com/"
        f"{account['username']}/",
    )

    st.divider()

    if st.button(
            "Validate Account",
            type="primary",
            width="stretch",
            key="validate_relationship_action",
    ):

        try:

            with st.spinner(
                    "Reevaluating account eligibility..."
            ):

                result = validate_action(
                    selected_id,
                    policy,
                )

        except Exception as exc:

            st.error(
                f"Validation could not be completed: {exc}"
            )

            return

        if result.eligible:

            st.success(
                "Account passed all local "
                "pre-action validation requirements."
            )

            st.caption(
                "Validation is not action authorization. "
                "No Instagram relationship has changed."
            )

        else:

            st.error(
                "Account did not pass pre-action validation."
            )

            for reason in result.reasons:

                st.markdown(f"- {reason}")

    st.caption(
        "Validation results represent a point-in-time "
        "assessment of local data."
    )

def render_relationship_management(df, lookback_days):

    st.subheader("Relationship Management")

    st.caption(
        "Translate intentional review decisions "
        "into meaningful audience curation."
    )

    if lookback_days is None:

        st.info(
            "Select a specific engagement period "
            "to manage audience relationships."
        )

        return

    # Apply the current classification policy.

    policy = get_curation_policy(lookback_days)

    classified = classify_audience(
        df,
        policy=policy,
    )

    # Derive candidates and local eligibility.

    candidates = get_removal_candidates(classified)

    eligible = get_eligible_candidates(candidates)

    metrics = calculate_relationship_metrics(classified)

    # Relationship management metrics.

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Removal Candidates",
        metrics["removal_candidates"],
    )

    col2.metric(
        "Locally Eligible",
        metrics["eligible_candidates"],
    )

    col3.metric(
        "Blocked Candidates",
        metrics["blocked_candidates"],
    )

    st.caption(
        "Eligibility is evaluated against the current "
        "local audience data and protection rules."
    )

    st.divider()

    st.subheader("Relationship Action Queue")

    if candidates.empty:

        st.info(
            "No accounts are currently awaiting action. "
            "Accounts marked Consider Removal in the "
            "Review Studio will appear here."
        )

        return

    # Identify locally eligible accounts.

    eligible_ids = set(
        eligible["user_id"].dropna().astype(str)
    )

    candidates["action_eligibility"] = (
        candidates["user_id"]
        .astype(str)
        .isin(eligible_ids)
        .map({
            True: "Eligible",
            False: "Blocked",
        })
    )
    candidates["blocking_reasons"] = [
        "; ".join(validate_candidate(row).reasons)
        or "None"
        for _, row in candidates.iterrows()
    ]

    # Eligibility distribution.

    chart_col, info_col = st.columns([3, 2])

    with chart_col:

        chart = create_donut_chart(
            labels=[
                "Eligible",
                "Blocked",
            ],
            values=[
                metrics["eligible_candidates"],
                metrics["blocked_candidates"],
            ],
            colors=[
                ELECTRIC_CYAN,
                NEUTRAL_GRAY,
            ],
            center_label="Candidates",
        )

        st.plotly_chart(
            chart,
            width="stretch",
            key="relationship_eligibility_chart",
            config={"displayModeBar": False},
        )

    with info_col:

        st.markdown("**Understanding Eligibility**")

        st.markdown(
            "**Eligible**  \n"
            "The account satisfies our current "
            "local eligibility requirements."
        )

        st.markdown(
            "**Blocked**  \n"
            "The account does not satisfy one or "
            "more eligibility requirements."
        )

        st.caption(
            "Local eligibility does not authorize "
            "or execute an Instagram action."
        )

    st.divider()

    # Action queue filters.

    col1, col2 = st.columns(2)

    with col1:

        eligibility_filter = st.selectbox(
            "Action Eligibility",
            [
                "All Candidates",
                "Eligible",
                "Blocked",
            ],
            key="relationship_eligibility_filter",
        )

    with col2:

        search = st.text_input(
            "Search username",
            placeholder="Enter a username...",
            key="relationship_username_search",
        )

    filtered = candidates.copy()

    if eligibility_filter != "All Candidates":

        filtered = filtered[
            filtered["action_eligibility"]
            == eligibility_filter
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

    filtered = filtered.sort_values("username")

    # Action queue directory.

    display = filtered[
        [
            "username",
            "relationship_status",
            "membership_status",
            "total_engagements",
            "curation_status",
            "curation_reason",
            "action_eligibility",
            "blocking_reasons",
            "review_notes",
            "review_updated_at",
        ]
    ].copy()

    display["relationship_status"] = (
        display["relationship_status"]
        .replace(RELATIONSHIP_LABELS)
    )

    display["membership_status"] = (
        display["membership_status"]
        .replace(MEMBERSHIP_LABELS)
    )

    display["curation_status"] = (
        display["curation_status"]
        .replace(CURATION_LABELS)
    )

    display = display.rename(columns={
        "username": "Username",
        "relationship_status": "Relationship",
        "membership_status": "Membership",
        "total_engagements": "Engagements",
        "curation_status": "Classification",
        "curation_reason": "Classification Reason",
        "action_eligibility": "Action Eligibility",
        "blocking_reasons": "Blocking Reasons",
        "review_notes": "Review Notes",
        "review_updated_at": "Last Reviewed",
    })

    st.caption(
        f"Showing {len(display):,} "
        f"of {len(candidates):,} candidates"
    )

    st.dataframe(
        display,
        hide_index=True,
        width="stretch",
        height=400,
    )

    st.divider()

    render_action_validation(
        candidates,
        policy,
    )

    st.divider()

    st.info(
        "Relationship actions are not yet enabled. "
        "All decisions and eligibility assessments "
        "remain local to this application."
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

    (
        overview_tab,
        curation_tab,
        review_tab,
        relationship_tab,
    ) = st.tabs(
        [
            "Audience Overview",
            "Curation Studio",
            "Review Studio",
            "Relationship Management",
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

    with relationship_tab:

        render_relationship_management(
            df,
            lookback_days,
        )

    st.divider()

    st.caption(
        "Audience Curation | Local workspace | Manual review"
    )


if __name__ == "__main__":

    main()
