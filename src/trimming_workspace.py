"""Streamlit audience trimming workspace."""
import hashlib
import json
from math import ceil
from urllib.parse import quote

from contextlib import closing
from src.trimming_orchestration import execute_confirmed_actions
from src.instagram_client import (
    authenticate_existing_session,
    get_expected_owner_id,
)
from src.trimming_execution import ExecutionStatus
import streamlit as st
import plotly.graph_objects as go

from src.trimming_policy import (
    TrimmingPolicy, TrimOperation, EngagementType,
    FollowingRelationshipFilter, FollowingSortOrder,
)
from src.trimming_engine import generate_trimming_preview, calculate_trimming_metrics
from src.trimming_batch import (
    rank_trim_candidates, exclude_candidates,
    select_trimming_batch, calculate_batch_metrics,
)

from src.trimming_manifest import create_trimming_manifest, serialize_manifest
from src.trimming_validation import validate_trimming_batch, confirm_trimming_batch
from src.action_history_workspace import (
    render_action_history_workspace,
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
    FollowingRelationshipFilter.ALL_OBSERVED: "All observed following",
    FollowingRelationshipFilter.FOLLOWING_ONLY_OBSERVED: "Following only (observed)",
    FollowingRelationshipFilter.CONFIRMED_NON_MUTUAL: "Confirmed non-mutual",
}
SORT_LABELS = {
    FollowingSortOrder.OLDEST_FIRST: "Oldest first",
    FollowingSortOrder.NEWEST_FIRST: "Newest first",
    FollowingSortOrder.ALPHABETICAL: "Alphabetical",
}
AGE_LABELS = {0: "Any connection age", 180: "At least 180 days", 365: "At least 1 year",
              1095: "At least 3 years", 1825: "At least 5 years", 3650: "At least 10 years"}


def get_operation_prefix(operation):
    return "trim_followers" if operation == TrimOperation.REMOVE_FOLLOWERS else "trim_following"


def render_follower_parameters(prefix):
    a, b, c = st.columns(3)
    days = a.selectbox("Lookback period (days)", [30, 60, 90, 180], index=2, key=f"{prefix}_days")
    threshold = b.number_input("Maximum observed engagements", min_value=0, value=0, step=1, key=f"{prefix}_threshold")
    grace = c.number_input("New connection grace (days)", min_value=0, max_value=365, value=14, step=1, key=f"{prefix}_grace")
    types = st.multiselect("Engagement types", list(EngagementType), default=list(EngagementType),
                           format_func=lambda t: t.value.replace("_", " ").title(), key=f"{prefix}_types")
    if not types:
        st.warning("Select at least one engagement type.")
        return None
    return dict(lookback_days=int(days), max_observed_engagements=int(threshold),
                new_connection_grace_days=int(grace), engagement_types=tuple(types))


def render_following_parameters(prefix):
    relationship = st.selectbox("Relationship filter", list(FollowingRelationshipFilter),
                                index=list(FollowingRelationshipFilter).index(FollowingRelationshipFilter.FOLLOWING_ONLY_OBSERVED),
                                format_func=lambda v: RELATIONSHIP_LABELS[v], key=f"{prefix}_relationship")
    a, b = st.columns(2)
    age = a.selectbox("Minimum following age", list(AGE_LABELS), index=2,
                      format_func=lambda v: AGE_LABELS[v], key=f"{prefix}_age")
    sort = b.selectbox("Ranking strategy", list(FollowingSortOrder), index=0,
                       format_func=lambda v: SORT_LABELS[v], key=f"{prefix}_sort")
    st.caption("Following trimming uses relationship evidence and connection age, not engagement counts.")
    if relationship == FollowingRelationshipFilter.FOLLOWING_ONLY_OBSERVED:
        st.caption("Following only (observed) does not establish confirmed non-mutual membership.")
    elif relationship == FollowingRelationshipFilter.CONFIRMED_NON_MUTUAL:
        st.caption("Requires evidence that the account does not follow you.")
    return dict(following_relationship_filter=relationship, minimum_following_age_days=int(age), following_sort_order=sort)


def render_trimming_parameters(operation, prefix):
    with st.expander("Trimming Parameters", expanded=True):
        follower_mode = operation == TrimOperation.REMOVE_FOLLOWERS
        parameters = render_follower_parameters(prefix) if follower_mode else render_following_parameters(prefix)
        a, b = st.columns(2)
        mutual = a.checkbox("Protect mutual connections", value=True, key=f"{prefix}_mutual")
        whitelist = b.checkbox("Protect whitelisted accounts", value=True, key=f"{prefix}_whitelist")
        if follower_mode:
            size = st.number_input("Proposed batch size", min_value=1, value=25, step=1, key=f"{prefix}_size")
        else:
            size = st.selectbox("Proposed batch size", [10, 25, 50, 100], index=1, key=f"{prefix}_size")
    if parameters is None:
        return None
    if not mutual or not whitelist:
        st.warning("A protection is disabled for this preview. This does not override execution safeguards.")
    return TrimmingPolicy(operation=operation, max_batch_size=int(size), protect_mutual_connections=mutual,
                          protect_whitelisted_accounts=whitelist, **parameters)


def render_trimming_analytics(evaluated, policy, prefix):
    metrics = calculate_trimming_metrics(evaluated)
    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:
        st.caption("Uses current local observations and its own lookback, independent of the sidebar period. Zero observed engagement does not establish inactivity.")
    else:
        st.caption("Uses reconciled following relationships and the latest local membership observations. Independent of the sidebar engagement period.")
    labels = ["Evaluated", "Candidates", "Protected", "Retained", "Unknown"]
    values = [metrics[k] for k in ("total_evaluated", "candidates", "protected", "retained", "unknown")]
    for col, label, value in zip(st.columns(5), labels, values):
        col.metric(label, f"{value:,}")
    if not evaluated.empty:
        fig = go.Figure(go.Pie(labels=labels[1:], values=values[1:], hole=.72, sort=False,
                               marker=dict(colors=[NEON_MAGENTA, ELECTRIC_CYAN, ACID_LIME, NEUTRAL_GRAY])))
        fig.update_layout(height=300, margin=dict(t=10,b=10,l=10,r=10), paper_bgcolor="rgba(0,0,0,0)",
                          legend=dict(orientation="h"), annotations=[dict(text=f"{len(evaluated):,}<br>Evaluated", x=.5,y=.5,showarrow=False)])
        st.plotly_chart(fig, width="stretch", key=f"{prefix}_distribution", config={"displayModeBar": False})
    if metrics["candidates_requiring_verification"]:
        st.caption(f'{metrics["candidates_requiring_verification"]:,} candidates have unconfirmed reciprocal membership. This is advisory, not a blocker.')


def get_directory_columns(operation):
    columns = {"candidate_rank": "Rank", "username": "Username"}
    if operation == TrimOperation.REMOVE_FOLLOWERS:
        columns.update({"follower_since": "Follower Since", "observed_engagements": "Observed Engagements"})
    else:
        columns.update({"following_since": "Following Since", "follower_membership_status": "Follower Membership"})
    columns.update({"requires_reciprocal_verification": "Verification Required", "trim_reason": "Reason"})
    return columns


def render_candidate_directory(ranked, columns, prefix):
    st.subheader("Ranked Candidate Directory")
    if ranked.empty:
        st.info("No candidates match these parameters.")
        return False
    search = st.text_input("Search candidates", key=f"{prefix}_search")
    visible = ranked.loc[ranked["username"].str.contains(search.strip(), case=False, regex=False, na=False)]
    st.dataframe(visible[list(columns)].rename(columns=columns), hide_index=True, width="stretch", height=350)
    st.caption(f"Showing {len(visible):,} of {len(ranked):,}. Search only filters the directory, not batch selection.")
    return True


def render_batch_export(batch, columns, policy, number, prefix):
    export = batch[["user_id", *columns]].copy()
    export.insert(0, "operation", policy.operation.value)
    for column in export.select_dtypes(include=["object", "string"]).columns:
        export[column] = export[column].map(lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v)
    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:
        filename = f"follower_trimming_preview_{policy.lookback_days}d_batch_{number}.csv"
    else:
        filename = f"following_trimming_preview_{policy.minimum_following_age_days}d_batch_{number}.csv"
    st.download_button("Export Proposed Batch (CSV)", export.to_csv(index=False).encode("utf-8-sig"),
                       file_name=filename, mime="text/csv", key=f"{prefix}_export")


def create_batch_fingerprint(batch, policy):
    """Fingerprint policy, ordered IDs and displayed evidence."""
    payload = {"operation": policy.operation.value, "policy": repr(policy),
               "records": batch.to_json(orient="records", date_format="iso")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def invalidate_selection(prefix):
    st.session_state.pop(f"{prefix}_selection_fingerprint", None)
    st.session_state.pop(f"{prefix}_approved_selection", None)
    st.session_state.pop(f"{prefix}_manifest", None)
    st.session_state.pop(f"{prefix}_confirmed_manifest", None)


def render_bulk_selection(batch, columns, policy, prefix):
    """Select a batch locally; review does not authorize execution."""
    st.subheader("Bulk Selection")
    st.caption("Select accounts to include in your final trimming preview.")
    fingerprint = create_batch_fingerprint(batch, policy)
    fingerprint_key = f"{prefix}_selection_fingerprint"
    selected_key = f"{prefix}_selected_ids"
    approval_key = f"{prefix}_approved_selection"
    revision_key = f"{prefix}_editor_revision"
    baseline_key = f"{prefix}_editor_baseline"
    ids = batch["user_id"].astype(str).tolist()

    def reset_editor(selected_ids):
        st.session_state[selected_key] = selected_ids.copy()
        st.session_state[baseline_key] = selected_ids.copy()
        st.session_state[approval_key] = None
        st.session_state.pop(f"{prefix}_manifest", None)
        st.session_state.pop(f"{prefix}_confirmed_manifest", None)
        st.session_state[revision_key] = st.session_state.get(revision_key, 0) + 1

    if st.session_state.get(fingerprint_key) != fingerprint:
        st.session_state[fingerprint_key] = fingerprint
        reset_editor(ids)

    a, b, _ = st.columns([1, 1, 3])
    if a.button("Select all", key=f"{prefix}_select_all"):
        reset_editor(ids)
    if b.button("Deselect all", key=f"{prefix}_deselect_all"):
        reset_editor([])

    editor = batch[["user_id", *columns]].copy()
    editor["user_id"] = editor["user_id"].astype(str)
    # Keep the input baseline unchanged while this editor key is active.
    editor.insert(0, "Selected", editor["user_id"].isin(st.session_state[baseline_key]))
    editor["Profile"] = editor["username"].map(lambda name: f"https://www.instagram.com/{quote(str(name), safe='')}/")
    editor = editor.rename(columns=columns).set_index("user_id")
    editor_key = f"{prefix}_editor_{fingerprint}_{st.session_state[revision_key]}"
    edited = st.data_editor(editor, hide_index=True, width="stretch", height=450, num_rows="fixed",
                            disabled=["_index", *[c for c in editor.columns if c != "Selected"]],
                            column_config={"Selected": st.column_config.CheckboxColumn("Selected", default=True),
                                           "Profile": st.column_config.LinkColumn("Profile", display_text="Open profile")},
                            key=editor_key)
    checked_ids = set(edited.index[edited["Selected"].fillna(False)].astype(str))
    selected_ids = [uid for uid in ids if uid in checked_ids]
    if selected_ids != st.session_state[selected_key]:
        st.session_state[selected_key] = selected_ids
        st.session_state[approval_key] = None
        st.session_state.pop(f"{prefix}_manifest", None)
        st.session_state.pop(f"{prefix}_confirmed_manifest", None)
    selected = batch.loc[batch["user_id"].astype(str).isin(selected_ids)].copy()
    count = len(selected)
    verification = int(selected["requires_reciprocal_verification"].fillna(True).sum())
    a, b, c = st.columns(3)
    a.metric("Selected accounts", count)
    b.metric("Deselected accounts", len(batch) - count)
    c.metric("Reciprocal uncertainty", verification)
    if selected.empty:
        st.info("Select at least one account to continue.")
        return selected
    if st.button(f"Review selected accounts ({count})", type="primary", key=f"{prefix}_review_selection"):
        st.session_state[approval_key] = {"fingerprint": fingerprint, "user_ids": selected_ids.copy()}
        st.session_state.pop(f"{prefix}_manifest", None)
        st.session_state.pop(f"{prefix}_confirmed_manifest", None)
    approval = st.session_state.get(approval_key)
    if approval and approval["fingerprint"] == fingerprint and approval["user_ids"] == selected_ids:
        st.subheader("Selection Summary")
        label = "Remove followers" if policy.operation == TrimOperation.REMOVE_FOLLOWERS else "Unfollow accounts"
        st.success(f"{count} accounts selected for dry-run review.")
        st.write(f"**Operation:** {label}")
        st.dataframe(selected[list(columns)].rename(columns=columns), hide_index=True, width="stretch", height=350)
        if verification:
            st.warning(f"{verification} selected accounts have unconfirmed reciprocal membership. This is advisory, not a blocker.")
        st.info("This is a reviewed local selection only. No Instagram actions have been performed or authorized.")
        render_manifest_download(batch, selected_ids, policy, fingerprint, prefix)
    return selected


def render_manifest_download(batch, selected_ids, policy, fingerprint, prefix):
    """Generate and download a manifest for the reviewed selection only."""
    st.subheader("Dry-Run Action Manifest")
    st.caption("Private JSON preview. This file does not authorize execution.")
    key = f"{prefix}_manifest"
    if st.button("Generate Dry-Run Manifest", key=f"{prefix}_generate_manifest"):
        st.session_state.pop(key, None)
        st.session_state.pop(f"{prefix}_confirmed_manifest", None)
        try:
            manifest = create_trimming_manifest(
                batch=batch,
                selected_user_ids=selected_ids,
                policy=policy,
                batch_fingerprint=fingerprint,
            )
            serialize_manifest(manifest)
            st.session_state[key] = manifest
        except Exception as exc:
            st.error(f"Unable to generate manifest: {exc}")
    manifest = st.session_state.get(key)
    if manifest is None:
        return
    if (manifest.get("batch_fingerprint") != fingerprint
            or manifest.get("operation") != policy.operation.value
            or {a["user_id"] for a in manifest["accounts"]} != set(selected_ids)):
        st.session_state.pop(key, None)
        st.session_state.pop(f"{prefix}_confirmed_manifest", None)
        return
    try:
        serialized = serialize_manifest(manifest)
    except (TypeError, ValueError) as exc:
        st.session_state.pop(key, None)
        st.session_state.pop(f"{prefix}_confirmed_manifest", None)
        st.error(f"Manifest validation failed: {exc}")
        return
    st.success(f'{manifest["selected_count"]:,} selected accounts included in dry-run manifest.')
    st.caption(f'Created: {manifest["created_at"]} | Reciprocal uncertainty: {manifest["verification_required_count"]:,}')
    with st.expander("View manifest JSON"):
        st.code(serialized, language="json")
    filename = f'{policy.operation.value.lower()}_dry_run_{manifest["manifest_fingerprint"][:12]}.json'
    st.download_button("Download Dry-Run Manifest (JSON)", serialized.encode("utf-8"),
                       file_name=filename, mime="application/json", key=f"{prefix}_download_manifest")


    selected = batch.loc[batch["user_id"].astype(str).isin(selected_ids)].copy()
    render_batch_validation(selected, policy, manifest, prefix)


def render_batch_validation(selected, policy, manifest, prefix):
    """Validate local evidence and bind confirmation to this manifest."""
    st.subheader("Batch Validation")
    result = validate_trimming_batch(selected, policy)
    a, b, c = st.columns(3)
    a.metric("Reviewable accounts", result.reviewable_count)
    b.metric("Blocked accounts", result.blocked_count)
    c.metric("Accounts with warnings", result.warning_count)
    st.caption("Validation uses local snapshot evidence, not a live Instagram lookup. "
               "Partial coverage and incomplete engagement history may affect the selection.")
    for blocker in result.batch_blockers:
        st.error(blocker)
    details = [{"Username": a.username, "Status": a.status.value,
                "Blockers": "; ".join(a.blockers), "Warnings": "; ".join(a.warnings)}
               for a in result.accounts]
    with st.expander("Account validation details"):
        st.dataframe(details, hide_index=True, width="stretch")
    confirmation_key = f"{prefix}_confirmed_manifest"
    fingerprint = manifest["manifest_fingerprint"]
    if not result.can_confirm:
        st.session_state.pop(confirmation_key, None)
        st.error("Resolve hard blockers or deselect blocked accounts before confirming.")
        return
    acknowledged = False
    if result.warning_count:
        st.warning("Advisory warnings do not prevent local batch confirmation.")
        acknowledged = st.checkbox(
            "I have reviewed these accounts and accept the advisory warnings.",
            key=f"{prefix}_ack_{fingerprint}",
        )
    can_confirm = confirm_trimming_batch(result, warnings_acknowledged=acknowledged)
    if not can_confirm:
        st.session_state.pop(confirmation_key, None)
    if st.button(f"Confirm selected batch ({result.selected_count})", type="primary",
                 disabled=not can_confirm, key=f"{prefix}_confirm_{fingerprint}"):
        st.session_state[confirmation_key] = fingerprint
    if can_confirm and st.session_state.get(confirmation_key) == fingerprint:
        st.success(f"{result.selected_count} accounts confirmed for local dry-run review.")
    st.caption("Local confirmation alone does not authorize Instagram actions.")
    if can_confirm and st.session_state.get(confirmation_key) == fingerprint:
        render_execution_controls(manifest, policy, prefix)


def render_proposed_batch(evaluated, ranked, policy, columns, prefix):
    st.subheader("Proposed Batch")
    names = dict(zip(ranked["user_id"], ranked["username"]))
    exclusion_key = f"{prefix}_exclusions"
    prior = st.session_state.get(exclusion_key, [])
    st.session_state[exclusion_key] = [uid for uid in prior if uid in names]
    excluded = st.multiselect("Exclude accounts from proposed batches", list(names),
                              format_func=lambda uid: names[uid], key=exclusion_key)
    available = exclude_candidates(ranked, excluded)
    batch_count = ceil(len(available) / policy.max_batch_size)
    st.caption(f"{len(excluded):,} excluded | {len(available):,} available | {batch_count:,} proposed batches")
    if not batch_count:
        invalidate_selection(prefix)
        st.info("All candidates are excluded.")
        return
    batch_key = f"{prefix}_batch_number"
    previous = st.session_state.get(batch_key, 1)
    st.session_state[batch_key] = min(max(previous, 1), batch_count)
    number = st.number_input("Batch number", min_value=1, max_value=batch_count, step=1, key=batch_key)
    batch = select_trimming_batch(ranked, policy=policy, excluded_user_ids=excluded, batch_number=int(number))
    metrics = calculate_batch_metrics(evaluated, ranked, batch, policy=policy)
    projection = "Projected follower records" if policy.operation == TrimOperation.REMOVE_FOLLOWERS else "Projected following records"
    labels = ["Proposed accounts", projection, "Projected reduction", "Reciprocal uncertainty"]
    values = [f"{len(batch):,}", f'{metrics["projected_remaining_accounts"]:,}',
              f'{metrics["projected_reduction_pct"]:.2f}%', f'{metrics["batch_requiring_verification"]:,}']
    for col, label, value in zip(st.columns(4), labels, values):
        col.metric(label, value)
    st.caption("These projections describe the entire proposed batch, before individual deselection.")
    render_bulk_selection(batch, columns, policy, prefix)
    if metrics["batch_requiring_verification"]:
        st.warning("Some proposed accounts have unconfirmed reciprocal membership. This is advisory, not a blocker. This batch is not authorized for execution.")
    render_batch_export(batch, columns, policy, number, prefix)
    st.caption("CSV exports the entire proposed batch, not just selected accounts. Private local preview. Projections refer to evaluated records, not confirmed live relationship counts. Batch numbering can change when data, parameters or exclusions change.")


def render_trimming_controls():
    st.header("Audience Trimmer")
    st.caption("Quality of connection over quantity. Audience curation, not audience judgment.")
    operation = st.radio("Trimming operation", list(TrimOperation), format_func=lambda v: OPERATION_LABELS[v],
                         horizontal=True, key="trim_operation")
    prefix = get_operation_prefix(operation)
    previous = st.session_state.get("trim_last_operation")
    if previous != operation.value:
        invalidate_selection(prefix)
        st.session_state["trim_last_operation"] = operation.value
    if operation == TrimOperation.REMOVE_FOLLOWERS:
        st.markdown("#### Engagement-Based Follower Trimming")
        st.caption("Identify follower removal candidates using observed engagement and relationship protections.")
    else:
        st.markdown("#### Relationship-Based Following Trimming")
        st.caption("Identify unfollow candidates using relationship membership, connection age and account protections.")
    st.info("Preview and review are read-only. Live changes require separate execution confirmation.")
    if st.session_state.get("trim_execution_report"):
        st.write("Last execution results")
        st.dataframe(st.session_state["trim_execution_report"], hide_index=True)
    try:
        policy = render_trimming_parameters(operation, prefix)
        if policy is None:
            invalidate_selection(prefix)
            return
        evaluated = generate_trimming_preview(policy)
        ranked = rank_trim_candidates(evaluated, policy=policy)
    except Exception as exc:
        invalidate_selection(prefix)
        st.error(f"Unable to generate trimming preview: {exc}")
        return
    render_trimming_analytics(evaluated, policy, prefix)
    columns = get_directory_columns(operation)
    if not render_candidate_directory(ranked, columns, prefix):
        invalidate_selection(prefix)
        return
    render_proposed_batch(evaluated, ranked, policy, columns, prefix)

def render_trimming_workspace():

    render_trimming_controls()

    st.divider()

    with st.expander(
            "Relationship Action History",
            expanded=False,
    ):

        render_action_history_workspace()


def render_execution_controls(manifest, policy, prefix):
    st.subheader("Execute confirmed selection")
    st.warning("Live changes may be irreversible. The unofficial Instagram API may restrict your account. Stop on errors; do not retry uncertain outcomes.")
    fingerprint = manifest["manifest_fingerprint"]
    names = {a["user_id"]: a["username"] for a in manifest["accounts"]}
    key = f"{prefix}_execute_{fingerprint}"
    # Require a successful single-account API action before offering a batch.
    modes = ["Single account"]
    if st.session_state.get("trim_single_verified", False):
        modes.append("Entire confirmed selection")
    mode = st.radio("Execution scope", modes, key=f"{key}_mode")
    if mode == "Single account":
        uid = st.selectbox("Account to modify", list(names), format_func=lambda v: names[v], key=f"{key}_account")
        ids = [uid]
    else:
        ids = list(names)
    scope = hashlib.sha256(json.dumps(ids).encode()).hexdigest()[:16]
    verb = "Remove followers" if policy.operation == TrimOperation.REMOVE_FOLLOWERS else "Unfollow accounts"
    st.write(f"**{verb}: {len(ids)} account(s)**")
    st.write(", ".join(names[uid] for uid in ids))
    consent = st.checkbox("I authorize these live changes and accept incomplete coverage, engagement evidence and reciprocal membership warnings.", key=f"{key}_{scope}_consent")
    if st.button(f"Execute {len(ids)} live action(s)", disabled=not consent, key=f"{key}_{scope}_run"):
        report = []
        try:
            client = authenticate_existing_session()
            with closing(execute_confirmed_actions(client, manifest, policy, ids,
                                                   expected_owner_id=get_expected_owner_id(), confirmed_manifest_fingerprint=fingerprint,
                                                   confirmed_user_ids=ids, warnings_acknowledged=consent)) as outcomes:
                for recorded in outcomes:
                    result = recorded.result
                    report.append({"Username": names[result.user_id], "Outcome": result.status.value,
                                   "Details": result.message, "Action ID": recorded.action_id})
                    if len(ids) == 1 and result.status == ExecutionStatus.COMPLETED:
                        st.session_state["trim_single_verified"] = True
        except Exception as exc:
            report.append({"Outcome": "STOPPED", "Details": str(exc)})
        finally:
            st.session_state["trim_execution_report"] = report
            invalidate_selection(prefix)
            st.cache_data.clear()
        st.rerun()
