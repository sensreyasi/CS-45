# Week 9 Final Acceptance Report

## Status

Week 9 is accepted and ready for closure.

Baseline commit: `4709256`
Review branch: `review/week9-final-acceptance`

## Delivered capabilities

- Persistent schema configurations and immutable versions
- Schema-field definitions, mappings and validation rules
- ADMIN-only schema configuration mutation and validation
- Schema-version selection persisted with ingestion jobs
- Worker resolution of the selected immutable schema version
- Schema-driven validation and transformations
- Consistent CSV, TSV, JSON and NDJSON processing
- Dataset-scoped duplicate and configuration-integrity handling
- PostgreSQL schema migration and final persistence structure
- Restricted PostgreSQL runtime identity
- Automatic ingestion lifecycle audit events
- Sanitised audit payloads and safe audit-failure handling
- CI and reusable Week 9 test fixtures

## Automated verification

| Check | Result |
| --- | --- |
| Ruff | Passed |
| Pytest | 602 passed |
| Skipped tests | 5 |
| Compileall | Passed |
| Alembic current | `615641db98a8 (head)` |
| Alembic drift check | No new upgrade operations |
| Compose validation | Passed |
| Git whitespace check | Passed |

The five skipped cases belong to
`tests/test_rejection_pagination_ui.py`. They require Node.js for browser-helper
execution and were skipped because Node.js was unavailable. They do not represent
failures in the Week 9 backend implementation.

## Docker runtime acceptance

| Component | Result |
| --- | --- |
| FastAPI backend | Healthy |
| Celery worker | Healthy and returned `pong` |
| PostgreSQL | Healthy |
| Redis | Healthy and returned `PONG` |
| MinIO | Healthy |
| Migration service | Exited successfully with code 0 |
| Runtime-role configuration | Exited successfully with code 0 |
| API health endpoint | Returned `{"status":"healthy"}` |

## Security acceptance

The backend connected to PostgreSQL using the restricted runtime identity:

```text
Runtime database role: app_runtime
Can create schema objects: False
