"""Single-account preflight and controlled relationship execution."""
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock

from src.dashboard_data import load_latest_snapshot
from src.trimming_engine import generate_trimming_preview
from src.trimming_policy import TrimmingPolicy, TrimOperation, normalize_reference_time
from src.trimming_manifest import MANIFEST_VERSION, serialize_policy, verify_manifest_fingerprint
from src.trimming_validation import validate_trim_account
from src.trimming_execution import normalize_user_id, execute_relationship_action, ExecutionResult, ExecutionStatus, utc_now
from src.action_history import record_action, get_action_history, ExecutionSource

MAX_SNAPSHOT_AGE_HOURS = 24
MAX_MANIFEST_AGE_MINUTES = 30
_EXECUTION_LOCK = Lock()

@dataclass(frozen=True)
class ExecutionPreflight:
    user_id: str
    manifest_fingerprint: str
    blockers: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def eligible(self):
        return not self.blockers


def parse_utc_timestamp(value):
    if not isinstance(value, str):
        raise ValueError('Timestamp must be a string')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.utcoffset() is None:
        raise ValueError('Timestamp must be timezone-aware')
    return parsed.astimezone(timezone.utc)


def validate_timestamp_age(timestamp, reference_time, maximum_age):
    try:
        age = reference_time - parse_utc_timestamp(timestamp)
    except (TypeError, ValueError):
        return False
    return timedelta(0) <= age <= maximum_age


def prepare_single_action(manifest, user_id, policy, *, confirmed_manifest_fingerprint,
                          confirmed_user_id, warnings_acknowledged=False, reference_time=None):
    user_id = normalize_user_id(user_id)
    if not isinstance(policy, TrimmingPolicy):
        raise TypeError('Invalid trimming policy')
    if not isinstance(warnings_acknowledged, bool):
        raise TypeError('warnings_acknowledged must be boolean')
    reference_time = normalize_reference_time(reference_time)
    blockers, warnings = [], []
    fingerprint = ''
    def result():
        return ExecutionPreflight(user_id, fingerprint, tuple(blockers), tuple(warnings))
    if not verify_manifest_fingerprint(manifest):
        blockers.append('Manifest fingerprint validation failed')
        return result()
    fingerprint = manifest['manifest_fingerprint']
    checks = [
        (manifest.get('manifest_version') == MANIFEST_VERSION, 'Unsupported manifest version'),
        (manifest.get('status') == 'DRY_RUN', 'Invalid manifest status'),
        (manifest.get('execution_authorized') is False, 'Manifest cannot independently authorize execution'),
        (manifest.get('operation') == policy.operation.value, 'Manifest operation mismatch'),
        (json.loads(json.dumps(manifest.get('policy'))) == json.loads(json.dumps(serialize_policy(policy))), 'Manifest policy mismatch'),
        (validate_timestamp_age(manifest.get('created_at'), reference_time, timedelta(minutes=MAX_MANIFEST_AGE_MINUTES)), 'Manifest expired or timestamp invalid'),
        (confirmed_manifest_fingerprint == fingerprint, 'Manifest confirmation mismatch'),
        (confirmed_user_id == user_id, 'Account confirmation mismatch'),
    ]
    blockers.extend(message for valid, message in checks if not valid)
    accounts = manifest.get('accounts')
    if not isinstance(accounts, list):
        blockers.append('Invalid manifest accounts')
        return result()
    if not all(isinstance(a, dict) for a in accounts):
        blockers.append('Invalid manifest account record')
        return result()
    ids = [a.get('user_id') for a in accounts]
    if not all(isinstance(v, str) and v.isascii() and v.isdigit() for v in ids):
        blockers.append('Invalid manifest account ID')
        return result()
    if len(ids) != len(set(ids)):
        blockers.append('Duplicate manifest account IDs')
    if manifest.get('selected_count') != len(ids):
        blockers.append('Manifest selection count mismatch')
    if len(ids) > policy.max_batch_size:
        blockers.append('Manifest exceeds maximum batch size')
    if ids.count(user_id) != 1:
        blockers.append('Account is not uniquely selected in manifest')
    if blockers:
        return result()
    relationship = 'followers' if policy.operation == TrimOperation.REMOVE_FOLLOWERS else 'following'
    snapshot = load_latest_snapshot(relationship)
    if snapshot is None:
        blockers.append('Target snapshot unavailable')
        return result()
    if snapshot.get('status') not in ('SUCCESS', 'PARTIAL'):
        blockers.append('Invalid snapshot status')
    if not validate_timestamp_age(snapshot.get('completed_at'), reference_time, timedelta(hours=MAX_SNAPSHOT_AGE_HOURS)):
        blockers.append('Target snapshot expired or timestamp invalid')
    if not snapshot.get('is_complete'):
        warnings.append('Target snapshot coverage is not confirmed complete')
    if blockers:
        return result()
    audience = generate_trimming_preview(policy, reference_time=reference_time)
    matching = audience[audience['user_id'].astype('string').eq(user_id).fillna(False)]
    if len(matching) != 1:
        blockers.append('Account is no longer uniquely eligible')
        return result()
    validation = validate_trim_account(matching.iloc[0], policy)
    blockers.extend(validation.blockers)
    warnings.extend(validation.warnings)
    latest = load_latest_snapshot(relationship)
    if latest is None or latest.get('snapshot_id') != snapshot.get('snapshot_id'):
        blockers.append('Target snapshot changed during validation')
    if policy.operation == TrimOperation.REMOVE_FOLLOWERS:
        warnings.append('Historical engagement coverage may be incomplete')
    if warnings and not warnings_acknowledged:
        blockers.append('Execution warnings require acknowledgment')
    return result()


@dataclass(frozen=True)
class RecordedExecution:
    result: ExecutionResult
    action_id: int


def execute_confirmed_actions(client, manifest, policy, user_ids, *, expected_owner_id,
                              confirmed_manifest_fingerprint, confirmed_user_ids,
                              warnings_acknowledged=False):
    """Yield persisted outcomes sequentially; stop on any non-success or exception.

    Caller must obtain explicit execution consent. No automatic retries.
    An unresolved attempt marker is persisted before each external modification.
    """
    if isinstance(user_ids, str) or isinstance(confirmed_user_ids, str):
        raise TypeError('Account IDs must be collections')
    ids = tuple(normalize_user_id(v) for v in user_ids)
    if not ids or len(ids) != len(set(ids)) or ids != tuple(confirmed_user_ids):
        raise ValueError('Execution selection does not match confirmation')
    if len(ids) > policy.max_batch_size:
        raise ValueError('Selection exceeds maximum batch size')
    if str(getattr(client, 'user_id', '')) != normalize_user_id(expected_owner_id):
        raise RuntimeError('Authenticated account owner mismatch')
    if not _EXECUTION_LOCK.acquire(blocking=False):
        raise RuntimeError('Another execution is in progress')
    try:
        for uid in ids:
            preflight = prepare_single_action(manifest, uid, policy,
                                              confirmed_manifest_fingerprint=confirmed_manifest_fingerprint,
                                              confirmed_user_id=uid, warnings_acknowledged=warnings_acknowledged)
            if not preflight.eligible:
                raise RuntimeError(f'{uid}: ' + '; '.join(preflight.blockers))
            history = get_action_history(user_id=uid, operation=policy.operation, limit=1)
            if history and history[0]['status'] == 'OUTCOME_UNKNOWN':
                raise RuntimeError(f'{uid}: unresolved prior attempt; verify manually before proceeding')
            if history and history[0].get('manifest_fingerprint') == preflight.manifest_fingerprint:
                raise RuntimeError(f'{uid}: already processed under this manifest')
            now = utc_now()
            marker = ExecutionResult(uid, policy.operation, ExecutionStatus.OUTCOME_UNKNOWN,
                                     'Execution started; final outcome not yet recorded', now, now)
            record_action(marker, ExecutionSource.API, manifest_fingerprint=preflight.manifest_fingerprint)
            outcome = execute_relationship_action(client, uid, policy.operation, confirmed=True,
                                                  protect_mutual_connections=policy.protect_mutual_connections, is_whitelisted=False)
            action_id = record_action(outcome, ExecutionSource.API, verified_at=outcome.verified_at,
                                      manifest_fingerprint=preflight.manifest_fingerprint)
            yield RecordedExecution(outcome, action_id)
            if outcome.status not in (ExecutionStatus.COMPLETED, ExecutionStatus.ALREADY_ABSENT):
                break
    finally:
        _EXECUTION_LOCK.release()
