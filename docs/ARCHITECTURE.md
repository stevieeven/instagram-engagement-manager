# Architecture

Local-first, single-account Python application with a Streamlit presentation layer and SQLite persistence.

```mermaid
flowchart TD
    E[Instagram JSON export] --> I[Export ingestion]
    A[Instagram observations] --> S[Snapshot and engagement ingestion]
    I --> D[(SQLite)]
    S --> D
    D --> R[Identity and relationship reconciliation]
    R --> T[Trimming policy and candidate ranking]
    T --> U[Streamlit review and dry-run manifest]
    U --> V[Execution preflight]
    V --> X[Relationship execution service]
    X --> H[Verified action history]
    H --> D
```

The execution path is experimental and currently restricted to the developer's configured account.

| Component | Responsibility |
|---|---|
| `main.py` | CLI entry point and database initialization |
| `app.py` | Streamlit application |
| `src/instagram_client.py` | Authentication and session reuse |
| `src/export_ingestion.py` | Idempotent export ingestion |
| `src/ingestion.py`, `src/refresh.py` | Observation collection and refresh coordination |
| `src/database.py` | SQLite schema and connection management |
| `src/identity_resolution.py` | Username-based mapping to observed stable IDs |
| `src/dashboard_data.py` | Audience queries and reconciliation |
| `src/trimming_policy.py`, `src/trimming_engine.py`, `src/trimming_batch.py` | Policy, classification and ranking |
| `src/trimming_manifest.py`, `src/trimming_validation.py` | Selection integrity and local validation |
| `src/trimming_orchestration.py`, `src/trimming_execution.py` | Preflight and relationship execution |
| `src/action_history.py`, `src/action_reconciliation.py` | Persistent outcomes and newer verified evidence |
| `tests/` | Regression tests |

## Evidence model

Exports provide historical relationship records and dates; live observations provide stable account IDs and membership evidence. Partial snapshots cannot establish absence. Engagement events distinguish observation timestamps from actual interaction timestamps when available. Verified relationship evidence can supersede older observations. Manifest hashes detect accidental changes, but are not cryptographic authorization signatures.

## Boundaries

Single-account local database, process-local coordination, incomplete historical engagement coverage, unofficial API dependency, and no distributed execution guarantees. The dashboard is not a hosted multi-tenant service.
