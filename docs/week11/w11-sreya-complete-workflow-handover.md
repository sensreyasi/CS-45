# W11 Sreya — API and Complete User Workflow Handover

## Scope

Sreya owns the user-facing production path:

Login → select immutable target profile/version → upload → monitor progress → inspect typed accepted records and rejection reasons → retry failed jobs safely.

This branch builds on PR #48 and completes Sreya's API/UI integration surface.

## Implemented

### Authentication UI integration

The browser workflow integrates against Diksha's published local-auth contract:

- POST /api/auth/login
- bearer session token
- 30-minute expiry supplied by the backend
- session restoration for the current browser tab
- explicit logout
- automatic logout on local expiry or HTTP 401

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

The final target-profile-version preservation must be verified against the concrete database repository.

### Typed accepted results

The UI displays accepted typed target records using:

- GET /api/v1/ingestions/{job_id}/target-records?limit=&offset=

The response is paginated with:

- total
- limit
- offset
- records

## Test coverage

backend/tests/test_w11_sreya_complete_workflow.py verifies:

- typed-result pagination metadata;
- invalid pagination rejection;
- login/profile/retry/typed-result UI controls;
- browser use of auth, target-profile, retry and typed-result APIs.

The Week 10 target-profile upload authentication regression was also corrected so the tests override the verified ADMIN principal rather than relying on a stale bearer token.

## External integration status

### Mayur target database — implementation now available on branch

The earlier handover recorded Mayur's branch as empty. That is no longer true.

Current comparison of:

feature/mayur-w10-target-database

against main shows **5 commits ahead** and includes:

- target profile and immutable version database models;
- target_profile_version_id on ingestion_jobs;
- target-profile repository with active-version resolution and immutable job binding;
- typed scientific target tables/repository;
- bounded scientific result reader;
- skipped-record persistence and counters;
- database tests and Alembic migrations.

This removes the earlier "repository does not exist" blocker.

However, that work is still on Mayur's separate branch and is not yet part of Sreya's PR branch or main. Sreya should not copy or duplicate those database files into this PR because that would create conflicting ownership and merge history.

### Remaining Sreya integration after Mayur's branch is merged/rebased

1. replace get_target_profile_reader() with an adapter around Mayur's TargetProfileRepository;
2. replace get_target_record_reader() with the authorized ScientificResultReader;
3. pass target_profile_version_id through job creation and bind it before queueing;
4. map Mayur's repository models into the frozen API contract without changing the public response shape;
5. verify dataset-scoped visibility with Diksha's authorization policy;
6. verify retries preserve the exact pinned target_profile_version_id even after deactivation;
7. run the authenticated real-client-file production path and record evidence.

### Diksha authentication dependency

Diksha's backend authentication remains in PR #54 / feature/diksha-w10-local-auth.

This branch integrates against that published interface without duplicating her backend implementation.

## Acceptance evidence required

Before calling the Sreya task production-complete, verify:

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

Sreya's API/UI work is implemented.

The previous database-availability blocker is now reduced to an **integration-order blocker**: Mayur's concrete repository exists on a separate branch and must be merged/rebased with the API contract before Sreya can safely finish the production wiring and end-to-end evidence.
