# W8-09 Integrated Real-Service Acceptance

## Status

**PASS — Week 8 functional acceptance completed**

- Execution date: 28 September 2026
- Executor: Mayur
- Baseline: integrated Week 8 `main` after PR #33
- Acceptance branch: `test/w8-independent-acceptance`


## Environment

The acceptance run used the complete local Docker Compose environment:

- FastAPI backend
- Celery worker
- Redis broker
- PostgreSQL
- MinIO object storage
- Alembic migrations
- Restricted PostgreSQL runtime role

The backend and Celery worker were healthy, migrations completed
successfully, and `GET /health` returned HTTP 200.

No bearer tokens, JWT secrets, database passwords, or other credentials
are included in this report.

## Defect Found and Corrected

The backend container did not receive the configured JWT environment
variables from Docker Compose. As a result, JWT mode remained disabled
inside the running backend even when the variables were present in
`.env`.

The backend service now receives:

- `AUTH_JWT_SECRET`
- `AUTH_JWT_ISSUER`
- `AUTH_JWT_AUDIENCE`

A focused regression test verifies that all three mappings remain in the
backend Compose service.

## Acceptance Results

| Scenario | Expected result | Actual result | Outcome |
|---|---|---|---|
| Request without credentials | HTTP 401 | HTTP 401, `Authentication required` | PASS |
| Valid JWT requesting missing job | HTTP 404 | HTTP 404, `Ingestion job not found` | PASS |
| Legacy static token while JWT mode is enabled | HTTP 401 | HTTP 401, invalid credentials | PASS |
| Admin A uploads valid CSV | Queued and processed asynchronously | HTTP 202; completed; 3/3 accepted | PASS |
| Viewer A reads owned job | HTTP 200 | HTTP 200 with correct counts | PASS |
| Viewer B reads User A job status | Concealed HTTP 404 | HTTP 404 | PASS |
| Viewer B reads User A rejections | Concealed HTTP 404 | HTTP 404 | PASS |
| Viewer attempts retry | HTTP 403 | HTTP 403 | PASS |
| Viewer attempts recovery | HTTP 403 | HTTP 403 | PASS |
| User B uploads the same file | Separate identity-scoped job | Separate job created and completed | PASS |
| Viewer A reads User B job | Concealed HTTP 404 | HTTP 404 | PASS |
| User A repeats identical upload | Reuse User A job only | Existing User A job returned; no User B disclosure | PASS |
| Mixed CSV processing | Persist accepted and rejected records | 8 processed; 4 accepted; 4 rejected | PASS |
| Structured rejection reporting | Safe structured reasons | Four structured rejection reasons returned | PASS |
| Failed-job retry | Resume without duplicate rows | Completed with errors; counts remained 8/4/4 | PASS |
| Interrupted-worker recovery | Resume from checkpoint safely | Completed with errors; counts remained 8/4/4 | PASS |
| Valid JSON ingestion | Complete successfully | 3/3 accepted | PASS |
| Valid NDJSON ingestion | Complete successfully | 3/3 accepted | PASS |

## Evidence Identifiers

The following identifiers came from the disposable local acceptance
environment:

- User A valid CSV job:
  `e3a7cee9-2ebe-4da8-83d9-ba4cca541293`
- User B valid CSV job:
  `29a9689d-0d06-473a-b8c1-c0107d61b02e`
- Mixed CSV retry/recovery job:
  `09de78bd-6b9e-4a3e-ba4e-edb563041dc9`
- JSON job:
  `9d333afd-96c6-4d5f-a522-695d52e711b2`
- NDJSON job:
  `232a82d5-3ab1-430d-af77-a6e93f7f938c`

Database verification for the mixed CSV job showed:

- Dataset owner: `w8-acceptance-user-a`
- Source format: CSV
- SHA-256 checksum persisted
- Dataset version persisted
- Accepted records: 4
- Rejected records: 4
- Validation errors: 4
- Checkpoint: batch 1, 8 processed, 4 accepted, 4 rejected
- Retry count after retry and recovery: 2

## Audit Identity Observation

The existing non-null `audit_events.actor` field provides the Week 8
audit-identity persistence contract, and the audit service has separate
automated coverage.

No audit events were automatically emitted by this upload, retry, or
recovery run because those runtime paths do not currently call
`record_audit_event()`. The Week 8 handover does not require that runtime
integration, so this is recorded as a transparent non-blocking follow-up
rather than manufactured acceptance evidence.

## Security Conclusions

- Valid signed JWTs are required when JWT mode is configured.
- Legacy static tokens are rejected in JWT mode.
- Dataset and job access is scoped using the verified JWT subject.
- Cross-user jobs are concealed using the same HTTP 404 response as
  nonexistent jobs.
- VIEWER identities cannot upload, retry, or recover jobs.
- Duplicate detection does not disclose another user's job identifier.
- Rejection messages are structured and do not expose credentials,
  internal paths, or stack traces.
- Retry and recovery preserve ownership, counts, and checkpointed rows.

## Final Decision

The integrated Week 8 implementation satisfies the tested authentication,
authorization, ingestion, rejection, duplicate-isolation, retry, recovery,
checkpoint, provenance, and cross-format acceptance scenarios.

Week 8 can proceed to final regression verification, CI review, PR merge,
Jira evidence updates, and parent-issue closure.

## Final Regression Verification

The final integrated verification completed successfully:

- Alembic current revision: `74a0d8db132f`
- Alembic head revision: `74a0d8db132f`
- Alembic schema check: no new upgrade operations detected
- Pytest: 475 passed, 5 skipped
- Ruff: passed
- Python compilation: passed
- Docker Compose configuration validation: passed
- Backend health endpoint: HTTP 200
- Known warning: one third-party Starlette/httpx deprecation warning

The earlier legacy-token test failures were caused by running the
legacy-mode suite while JWT environment variables were active. The suite
passed completely when JWT mode was explicitly disabled for the
legacy-token test run. JWT mode was separately verified through the
real-service acceptance scenarios and focused automated tests.
