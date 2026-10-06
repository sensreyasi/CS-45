# Week 9 Final Acceptance Report

## Status

Week 9 final closure verification passed.

Closure baseline commit: `aec0278`
Closure branch: `feature/week9-final-closure`

## Delivered capabilities

- Persistent schema configurations and immutable versions
- Schema-field definitions, mappings and validation rules
- Production schema-configuration API mounted in FastAPI
- ADMIN-only schema creation, versioning and sample validation
- ADMIN-only configuration activation and deactivation
- Schema-version selection persisted with ingestion jobs
- Inactive configurations blocked from new ingestion selection
- Existing jobs retain immutable versions for retry and provenance
- Worker resolution of the selected immutable schema version
- Schema-driven validation and transformations
- Consistent CSV, TSV, JSON and NDJSON processing
- Dataset-scoped duplicate and configuration-integrity handling
- PostgreSQL schema migration and final persistence structure
- Restricted PostgreSQL runtime identity
- Automatic ingestion lifecycle audit events
- Automatic schema lifecycle audit events for creation, versioning,
  selection, validation, activation and deactivation
- Sanitised audit payloads and safe audit-failure handling
- CI and reusable Week 9 test fixtures

## Final closure additions

The final closure review identified and resolved production integration gaps
that were not covered by the earlier acceptance baseline:

- mounted the schema-configuration router in the production application;
- replaced placeholder dependencies with the SQLAlchemy repository and
  schema-driven validator;
- added production tests for all schema-configuration routes;
- added automatic schema lifecycle audit-event emission;
- added ADMIN activation and deactivation operations;
- prevented inactive configurations from being selected by new ingestion
  jobs;
- retained immutable version resolution for existing job retry and
  provenance workflows.

## Automated verification

| Check | Result |
| --- | --- |
| Ruff | Passed |
| Pytest | 618 passed |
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
