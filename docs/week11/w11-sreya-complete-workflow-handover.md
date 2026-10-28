# W11 Sreya — API and Complete User Workflow Handover

## Scope

Sreya owns the user-facing production path:

Login → select immutable target profile/version → upload → monitor progress → inspect typed accepted records and rejection reasons → retry failed jobs safely.

This branch builds on PR #48 and completes the API/UI pieces that can be implemented before the concrete target-profile/PostgreSQL repository is available.

## Implemented

### Authentication UI integration

The browser workflow now integrates against Diksha's published local-auth contract:

- POST /api/auth/login
- bearer session token
- 30-minute expiry supplied by the backend
- session restoration for the current browser tab
- explicit logout
- automatic logout on local expiry or HTTP 401

The UI no longer requires a user to manually paste a bearer token. A hidden compatibility field remains only to avoid breaking the existing browser request helper/tests.

### Target profile/version selection

After login the UI calls:

- GET /api/v1/target-profiles
- GET /api/v1/target-profiles/{profile_id}/versions

Only active profiles/versions are presented for new uploads.

The selected immutable target_profile_version_id is included in the multipart upload request.

### Upload/progress/rejection workflow

Existing production paths remain connected for:

- POST /api/files/upload
- GET /api/v1/ingestions/{job_id}
- GET /api/v1/ingestions/{job_id}/rejections?limit=&offset=

The UI preserves status counters and paginated rejection reasons.

### Retry workflow

Failed jobs expose a Retry action that calls:

- POST /api/v1/ingestions/{job_id}/retry

The retry API already preserves the stored job configuration through the existing retry service. The final target-profile-version preservation must be verified once the database column/repository is merged.

### Typed accepted results

The UI displays accepted typed target records using:

- GET /api/v1/ingestions/{job_id}/target-records?limit=&offset=

The API response is now explicitly paginated with:

- total
- limit
- offset
- records

The current contract adapter still loads through TargetRecordReader and slices the returned collection. Mayur's concrete repository should implement database-side bounded pagination when it replaces the protocol adapter.

## Test coverage added

backend/tests/test_w11_sreya_complete_workflow.py verifies:

- typed-result pagination metadata;
- invalid pagination rejection;
- login/profile/retry/typed-result UI controls;
- browser use of auth, target-profile, retry and typed-result APIs.

Existing Week 10 target-profile tests remain applicable.

## External integration status

### Blocking dependency — Mayur target database

At the time this branch was prepared, comparing:

feature/mayur-w10-target-database

against main showed **0 commits ahead / 0 changed files**.

Therefore the following cannot honestly be completed by Sreya alone yet:

1. replacing get_target_profile_reader() with a real SQLAlchemy repository;
2. replacing get_target_record_reader() with the real typed PostgreSQL repository;
3. persisting target_profile_version_id on ingestion_jobs;
4. verifying retry preserves the stored immutable target-profile version in PostgreSQL;
5. proving typed target rows through the final database-backed path.

These are hard dependencies on Mayur's database/schema/repository deliverable.

### Diksha authentication dependency

Diksha's current auth work is available in PR #54 / feature/diksha-w10-local-auth.

This branch integrates against that published API contract but does not duplicate Diksha's backend authentication implementation.

Required integration order:

1. merge/rebase Diksha PR #54;
2. merge/rebase Mayur target database/repository work;
3. replace the safe 503 target-profile/target-record dependencies with concrete repository adapters;
4. run the full authenticated real-file path;
5. hand evidence to Yuze.

## Acceptance evidence required after database merge

Before calling the full Sreya task production-complete, verify:

- login succeeds with a real database user;
- logout/session expiry blocks protected operations;
- profile list/version list come from PostgreSQL;
- upload persists the selected immutable target_profile_version_id;
- status counters reflect the real worker;
- completed jobs return bounded typed result pages from PostgreSQL;
- rejected records show bounded reason pages;
- a failed job retry keeps the same target profile version;
- VIEWER cannot upload/retry;
- inaccessible dataset/job results remain protected.

## Current conclusion

Sreya's API/UI integration surface is implemented and ready for the shared integration branch.

The remaining production blocker is not a missing Sreya UI/API contract: it is the absent concrete target-profile/typed-result PostgreSQL repository and ingestion-job target-profile persistence owned by the database integration work.
