# Week 6 — Sreya's implementation verification

Date: 2026-09-19
Branch: `feature/sreya-week6-auth-integration`
Verified implementation commit: `ec090be`
Review PR: https://github.com/sensreyasi/CS-45/pull/18

## Automated checks

- Full local backend suite: 400 passed, 1 dependency deprecation warning.
- GitHub Actions run #111: passed, including pytest, enforced Ruff,
  Bandit, dependency audit, secret scan, and database migrations.
- CI evidence: https://github.com/sensreyasi/CS-45/actions/runs/35443342458

## Local real-service verification

The latest implementation was built as `cs45-week6-preview:ec090be`
and started on port 8103 without replacing the existing services.

- Health endpoint: healthy.
- Two simultaneous identical 5,000-record CSV uploads:
  both returned HTTP 202 and the same job ID.
- Shared job `36eb88a7-9602-4955-a384-c41c8fb8c7b5`:
  completed with 5,000 accepted, 0 rejected, and 0 errors.
- PostgreSQL confirmed 5,000 accepted rows and 5,000 distinct
  row numbers for that shared job.
- Uploading the same content after completion:
  HTTP 200 with the original job ID.
- Uploading changed content under the same filename:
  HTTP 202 with a new job ID,
  `f88608b7-f3a4-4536-9ea9-f0e89a7838de`.
- PostgreSQL confirmed two dataset versions with distinct checksums.
- The new-version job completed with 5,000 accepted records,
  0 rejected records, and 0 errors.
- PostgreSQL confirmed 5,000 accepted rows and 5,000 distinct
  row numbers for the new-version job.

## Scope and outstanding acceptance

These are local implementation checks, not independent QA sign-off.
The earlier 100,000-record interrupted-worker recovery test was run
on the recovery worktree; it has not been repeated on this latest
combined preview.

Still required before claiming overall Week 6 completion:
- Independent review and controlled integration of security PR #13
  and recovery/pagination PR #17.
- Review of combined authentication, recovery, and database
  transaction behavior. Draft PR #18 is an integration preview,
  not an independently approved merge.
- Final PostgreSQL and real-service acceptance on the reviewed,
  merged shared branch, including Yuze's required QA evidence.
- Final release documentation and handoff.

A later QA-simulated failed-job retry completed successfully on this
preview; see the live retry evidence below.

## Additional API acceptance and retry-safety checks

Live checks on the auth-enabled preview at port 8103:

- Missing or invalid bearer token on job read: HTTP 401.
- VIEWER job read: HTTP 200; VIEWER retry: HTTP 403.
- ADMIN retry of a completed job: HTTP 409.
- ADMIN recovery of a completed job: HTTP 409.
- Unknown job read: safe HTTP 404.
- Authentication, RBAC, and safe-error checks: PASS.

Two pre-existing failed jobs were examined for live retry.
Their source objects were missing from object storage (404), so
neither was retried. Automated retry tests passed in the backend
suite; the subsequent QA-simulated failed-job retry succeeded (see below). No existing services were restarted for these checks.

The later documentation and Compose changes also passed GitHub
Actions CI run #117. Independent review, shared-branch integration,
and final QA sign-off remain outstanding.

## Live failed-job retry evidence

A QA-only job was placed in a simulated failed state after verifying
that its source object was available. This tests the live retry route
and worker processing; it does not claim that a naturally occurring
worker or storage failure was reproduced.

- QA job ID: `2703e1fb-d736-47f3-8a05-e0b0251be317`.
- ADMIN retry returned HTTP 200 and reused that job ID.
- The retried job completed: 5,000 accepted, 0 rejected, 0 errors.
- PostgreSQL confirmed 5,000 stored rows and 5,000 distinct row numbers.
- The original completed job remained unchanged at 5,000 stored rows.
- Result: live retry with verified source **PASS**
  (QA-simulated failed state).

Independent review, integration into the shared branch, and final
team QA sign-off remain outstanding.

## Latest-build controlled worker recovery — PASS

- Local isolated test using the same image as the Week 6 preview API and worker; separate Redis broker, shared test PostgreSQL and MinIO services.
- Job 57050cc5-9ab6-49eb-b6ff-0f252b80440a: worker stopped after a committed 1,000-record checkpoint (exit 137).
- Before recovery: processing, 1,000 accepted, 1,000 stored and 1,000 distinct row numbers.
- ADMIN recovery returned HTTP 200 with the original job ID; the isolated worker resumed processing.
- Final database verification: completed; 100,000 processed and accepted; zero rejected and errors; checkpoint batch 100 at 100,000; 100,000 stored accepted rows and 100,000 distinct row numbers; both output locations recorded.
- Scope: Sreya local final-build verification, not independent QA or shared-branch release sign-off.
