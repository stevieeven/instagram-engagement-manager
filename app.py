
import streamlit as st
import plotly.graph_objects as go


from src.dashboard_data import (
    load_audience,
    calculate_metrics
)


st.set_page_config(
    page_title="Audience Curation",
    page_icon="🎧",
    layout="wide"
)


def create_donut_chart(labels, values, colors, center_label):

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
                        width=2
                    )
                ),
                textinfo="none",
                hovertemplate=(
                    "%{label}<br>"
                    "Accounts: %{value:,}<br>"
                    "Percentage: %{percent}"
                    "<extra></extra>"
                )
            )
        ]
    )

    fig.update_layout(
        height=320,
        margin=dict(
            t=20,
            b=20,
            l=10,
            r=10
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(
            color="#E8E8ED"
        ),
        showlegend=True,
        legend=dict(
            orientation="h",
            x=0.5,
            xanchor="center",
            y=-0.1,
            yanchor="top"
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
                showarrow=False
            )
        ]
    )

    return fig

# Data loading

@st.cache_data(ttl=60)
def get_audience(lookback_days):
    return load_audience(lookback_days)


st.title("Audience Curation")
st.caption("Quality of connection over quantity.")

st.sidebar.header("Audience Preferences")

lookback_options = {
    "Last 30 days": 30,
    "Last 60 days": 60,
    "Last 90 days": 90,
    "Last 180 days": 180,
    "All collected engagement": None
}

selected_period = st.sidebar.selectbox(
    "Engagement period",
    list(lookback_options.keys()),
    index=2
)

lookback_days = lookback_options[selected_period]

st.sidebar.divider()

st.sidebar.caption(
    "Quality of connection over quantity."
)

st.sidebar.info(
    "Engagement dates are approximate when "
    "exact timestamps are unavailable. "
    "Historical collection is incomplete."
)

if st.button("Refresh data"):
    st.cache_data.clear()

try:
    df = get_audience(lookback_days)

except Exception as exc:
    st.error(f"Unable to load audience data: {exc}")
    st.stop()

if df.empty:
    st.info("No audience data is available.")
    st.stop()

metrics = calculate_metrics(df)


# Audience overview

st.divider()

st.subheader("Audience Overview")

col1, col2, col3, col4 = st.columns(4)

col1.metric(
    "Followers",
    metrics["followers"]
)

col2.metric(
    "Following",
    metrics["following"]
)

col3.metric(
    "Mutual Connections",
    metrics["mutual"]
)

col4.metric(
    "Unique Accounts",
    metrics["total_accounts"]
)


# Engagement overview

st.divider()

st.subheader("Engagement Insights")

col1, col2, col3 = st.columns(3)

col1.metric(
    "Engagement Observed",
    metrics["engaged_followers"]
)

col2.metric(
    "No Engagement Observed",
    metrics["no_engagement_observed"]
)

col3.metric(
    "Unknown",
    metrics["unresolved_followers"]
)

st.caption(
    f"{selected_period} • "
    "Based on collected engagement data. "
    "No observed engagement does not establish inactivity."
)


# Audience visualizations

st.divider()

st.subheader("Audience Composition")

chart_col1, chart_col2 = st.columns(2)

with chart_col1:

    st.markdown("**Relationship Distribution**")

    relationship_labels = [
        "Mutual",
        "Followers Only",
        "Following Only"
    ]

    relationship_values = [
        metrics["mutual"],
        metrics["followers"] - metrics["mutual"],
        metrics["following"] - metrics["mutual"]
    ]

    relationship_chart = create_donut_chart(
        labels=relationship_labels,
        values=relationship_values,
        colors=[
            "#D946EF",  # Neon Magenta
            "#22D3EE",  # Electric Cyan
            "#A3E635"   # Acid Lime
        ],
        center_label="Accounts"
    )

    st.plotly_chart(
        relationship_chart,
        width="stretch",
        key="relationship_chart",
        config={"displayModeBar": False}
    )


with chart_col2:

    st.markdown("**Follower Engagement**")

    engagement_labels = [
        "Observed",
        "Not Observed",
        "Unknown"
    ]

    engagement_values = [
        metrics["engaged_followers"],
        metrics["no_engagement_observed"],
        metrics["unresolved_followers"]
    ]

    engagement_chart = create_donut_chart(
        labels=engagement_labels,
        values=engagement_values,
        colors=[
            "#A78BFA",
            "#60A5FA",
            "#64748B"
        ],
        center_label="Followers"
    )

    st.plotly_chart(
        engagement_chart,
        width="stretch",
        key="engagement_chart",
        config={"displayModeBar": False}
    )

st.caption(
    f"Engagement period: {selected_period}. "
    "Based on available collected evidence."
)


# Audience directory

st.divider()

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
            "Following Only"
        ]
    )

with col2:

    engagement = st.selectbox(
        "Engagement",
        [
            "All",
            "Engagement Observed",
            "No Engagement Observed",
            "Unknown"
        ]
    )

with col3:

    search = st.text_input(
        "Search username",
        placeholder="Enter a username..."
    )


# Apply relationship filters

filtered = df.copy()

if relationship == "Followers":
    filtered = filtered[filtered["is_follower"] == 1]

elif relationship == "Following":
    filtered = filtered[filtered["is_following"] == 1]

elif relationship == "Mutual Connections":
    filtered = filtered[filtered["is_mutual"] == 1]

elif relationship == "Followers Only":
    filtered = filtered[
        filtered["relationship_status"] == "FOLLOWER_ONLY"
        ]

elif relationship == "Following Only":
    filtered = filtered[
        filtered["relationship_status"] == "FOLLOWING_ONLY"
        ]


# Apply engagement filters

engagement_mapping = {
    "Engagement Observed": "ENGAGEMENT_OBSERVED",
    "No Engagement Observed": "NO_ENGAGEMENT_OBSERVED",
    "Unknown": "IDENTITY_UNRESOLVED"
}

if engagement != "All":

    filtered = filtered[
        filtered["engagement_evidence_status"]
        == engagement_mapping[engagement]
        ]


# Apply username search

if search.strip():

    filtered = filtered[
        filtered["username"].str.contains(
            search.strip(),
            case=False,
            regex=False,
            na=False
        )
    ]


# Prepare display data

display = filtered[
    [
        "username",
        "relationship_status",
        "total_engagements",
        "post_likes",
        "post_comments",
        "story_likes",
        "engagement_evidence_status"
    ]
].copy()

display["relationship_status"] = (
    display["relationship_status"].replace({
        "MUTUAL": "Mutual",
        "FOLLOWER_ONLY": "Follower Only",
        "FOLLOWING_ONLY": "Following Only"
    })
)

display["engagement_evidence_status"] = (
    display["engagement_evidence_status"].replace({
        "ENGAGEMENT_OBSERVED": "Observed",
        "NO_ENGAGEMENT_OBSERVED": "Not Observed",
        "IDENTITY_UNRESOLVED": "Unknown"
    })
)

display = display.rename(columns={
    "username": "Username",
    "relationship_status": "Relationship",
    "total_engagements": "Engagements",
    "post_likes": "Post Likes",
    "post_comments": "Comments",
    "story_likes": "Story Likes",
    "engagement_evidence_status": "Engagement Status"
})

st.caption(
    f"Showing {len(display):,} of {len(df):,} accounts"
)

st.dataframe(
    display,
    hide_index=True,
    width="stretch",
    height=500
)

st.divider()

st.caption(
    "Audience Curation • Local workspace • Read-only"
)
