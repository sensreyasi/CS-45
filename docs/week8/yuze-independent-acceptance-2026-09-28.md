# Independent acceptance on the integrated Week 8 baseline

Date: 2026-09-28 (Australia/Sydney). Work performed for Yuze, using independently authored HTTP tests and fresh disposable services. This is separate from the existing acceptance report executed by Mayur.

Application commit: **289614297011bf5dc6e5d3cc7a9152e09b72261f** (`main` fetched before testing).
Acceptance branch: `codex/week8-independent-acceptance`.

## Decision

**Not accepted for unconditional Week 8 closure.** Identity/resource access and principal recovery scenarios pass, but a reproducible in-flight duplicate defect violates the scoped concurrency requirement. Valid NDJSON with the browser fallback MIME also remains rejected. The original repository regression count alone cannot establish that these live scenarios work.

Local issue-ready descriptions are in [independent-blocker-drafts.md](independent-blocker-drafts.md). They have not been posted to GitHub, and no closure or Jira status was changed. Production application code was not modified to make tests pass.

## Execution results

Independent live acceptance: **41 distinct scenarios; 37 passed and 4 failed**, representing two product defects. Results combine the initial and supplemental runs by scenario name, using the corrected retry rerun as the final result. They are not a claim of one uninterrupted 41-case run.

Original backend regression on an archive of the recorded application commit: **475 passed, 5 skipped, 1 warning**. The five skips required Node, unavailable in the Linux backend container. The pagination module was then executed on Windows with Node: **6 passed**, covering all five skipped scenarios plus one previously passing case. This is separate verification across environments, not a single 480-pass run. The original suite uses component mocks and does not replace the real-service acceptance evidence.

The four final failures are the initial JSON concurrent duplicate case, deterministic PROCESSING-state duplicate cases for JSON and NDJSON, and the NDJSON fallback MIME case. No other final acceptance scenario failed.

## Independently verified behaviour

- Missing/invalid JWTs, expired tokens, absent subject, unsupported role, wrong issuer/audience, bad signature and legacy tokens in JWT mode are rejected with 401 on upload/status/rejection/retry/recover routes.
- Two distinct subjects can read their own jobs as VIEWERs and cannot read the other subject's jobs. Inaccessible and missing job status/rejection responses have identical 404 status and response bytes.
- ADMIN can read jobs across subjects, as required by the global ADMIN contract.
- Both VIEWER identities receive the same 403 for retry/recover on their own, other and nonexistent jobs. Upload is also forbidden. This is role-before-resource behaviour, not an expectation that all mutation denials return 404.
- A third, independent subject gains read access only after an explicit PostgreSQL READ grant; revocation removes access. Permission grants are test fixture setup because there is no grant-management UI/API in scope.
- Valid/mixed/all-invalid CSV, JSON and NDJSON process through real HTTP, Celery, PostgreSQL and MinIO. Raw bytes and accepted/rejected output counts match database/API totals, with unique record indexes and error keys.
- Completed identical uploads reuse the owner's job. Identical bytes/name uploaded by a different ADMIN subject create a different owned dataset/job. A changed upload creates a new version within the original owner's dataset.
- JSON and NDJSON worker interruption was real SIGKILL, not manual job-status editing. Both were interrupted at 1,000 processed records with a committed checkpoint. Recovery while the original worker was active returned 409. After termination/restart, `/recover` completed each 12,000-record job with 6,000 accepted, 6,000 rejected and 12,000 errors. Existing accepted record IDs and checkpoint IDs survived; owner/dataset/version did not change; the other VIEWER remained denied. MinIO result counts matched and no duplicate record/error keys were present.
- Authorized rejection pagination returned 51 records and all 102 unique reasons across three pages, including physical source lines. A synthetic persisted error fixture confirmed that real HTTP rejection responses remove password/token/path canaries and raw script tags. Unauthorized readers received no error details. This is API sanitisation evidence, not a fresh browser XSS test.
- Backend and worker independently reported database identity `app_runtime`. PostgreSQL reported no superuser/create-role/create-database/bypass-RLS privileges and no CREATE permission on public schema.
- The original migration/provisioning services succeeded, and `alembic check` reported no new upgrade operations.

- A real MinIO outage caused a queued mixed-file job to fail after starting the worker. After restoring storage and the worker, `/retry` completed with 50 accepted, 50 rejected and 100 errors. Ownership, dataset/version identity and raw bytes were preserved, and cross-user access remained denied.

## Failed scenarios and scope

**Same-scope in-flight duplicate protection:** the initial two-request JSON concurrency case returned two jobs. The small NDJSON concurrency case happened to pass, so a deterministic follow-up held the original worker in PROCESSING after its first checkpoint. Both JSON and NDJSON then returned a second job for identical bytes/name/subject; both jobs completed. `REUSABLE_JOB_STATUSES` includes `running` but not the worker's actual `processing` state. Suggested owners: Ankush, with Mayur/Sreya reviewing integration. This is not a cross-user disclosure: cross-scope isolation passed.

**NDJSON fallback MIME:** a valid `.ndjson` uploaded as `application/octet-stream` returns 415/UPLOAD-003. Explicit NDJSON MIME works. This reproduces the browser-compatible intake path over HTTP; a new browser chooser test was not performed. Suggested owners: Ankush/Sreya. If the team narrows browser support, it must explicitly record that acceptance limitation.

See XML and observations for exact identifiers. The main concurrent JSON test aborts before its later version assertions, so a separate completed-duplicate/version case was executed to avoid incorrectly treating those assertions as covered.

## Reproduction

Prerequisites: Docker Desktop running; Python with pytest, httpx, psycopg2, boto3; repository access. Use the recorded commit plus these new test scripts. Prepare outside any shared deployment.

```powershell
$runPath = python backend/tests/prepare_independent_stack.py
$project = Split-Path $runPath -Leaf
$compose = Join-Path $runPath 'compose.json'
docker compose -p $project -f $compose up -d --build --wait --wait-timeout 180
$env:QA_RUN = $runPath
python -m pytest backend/tests/acceptance_live.py --rootdir=. --confcutdir=backend/tests -o addopts='' -ra --tb=short "--junitxml=$runPath/results.xml"
python backend/tests/run_independent_regression.py $runPath
docker compose -p $project -f $compose run --rm --no-deps migrate alembic check
# After saving evidence, remove only this generated stack:
docker compose -p $project -f $compose down -v
```

The preparer resolves the original Compose services using generated test-only JWT, migration, runtime and MinIO credentials. It removes fixed container names, scopes volumes, binds random host ports to loopback and limits the worker to one process for repeatable fault injection. The recorded initial run used a newly created `week8_default` network inherited from Compose resolution; the preparer was then improved to scope future network names to the generated project too. No application implementation was changed.

Positive requests use freshly signed HS256 JWTs with issuer/audience/expiration and subject/role. API and worker use the restricted runtime account; the host verification connection uses the migration account only for observation and explicit fixture setup. The worker receives no end-user JWT. Database writes used for fixture grants and the sanitisation canary are distinguished from the actual worker termination/retry workflows.

## Evidence and limitations

Shareable evidence: [scenario matrix](evidence/2026-09-28/acceptance-matrix.json), [initial results](evidence/2026-09-28/results.xml), [supplemental results](evidence/2026-09-28/supplemental.xml), [corrected retry result](evidence/2026-09-28/retry.xml), [backend regression](evidence/2026-09-28/regression.xml), [Node pagination results](evidence/2026-09-28/pagination-node.xml), and [job observations](evidence/2026-09-28/observations.jsonl). Generated secret values were checked against these curated files before sharing.

Harness corrections: the first storage-outage attempt inadvertently restarted MinIO through Compose dependencies; a later attempt needed its host S3 client refreshed after the service's random port changed. The corrected retry case passed and supersedes the earlier harness failure. An initial host regression attempt lacked Celery and failed collection; the completed container regression above is the authoritative regression result. These setup problems are not counted as application defects.

Cleanup completed successfully: only project `acceptance-4a0cba96`, its disposable volumes and the network created for this run were removed. Evidence remains on disk. Docker Engine version was 29.8.0.

Generated evidence directory: `backend/tests/test-results/acceptance-4a0cba96/` in this acceptance worktree. It includes result XML, per-job observations, service health and migration-check output. The directory is ignored by Git because its Compose/secrets files contain disposable credentials. Share only the curated evidence files, never `secrets.json` or `compose.json`.

The original worktree and its uncommitted Week 6 tests were preserved. Tests were run on Windows Python 3.14.7/pytest 9.1.1 against Linux Docker services, using PostgreSQL 16, Redis 7.4.11-alpine and MinIO. These are independent real-service acceptance results, not SQLite or mocked API results. The separately executed repository suite includes mocks/component tests and must be reported separately.

The first main pytest invocation inherited the outer report configuration; its explicit JUnit output still resides in the evidence directory above. Subsequent invocations set `--confcutdir` and `--rootdir` to isolate configuration. No local SQLite fixture replaced the externally running API or PostgreSQL connections.

No new browser interaction, full-system peak-memory benchmark, external identity-provider integration, production deployment or current GitHub Actions rerun is claimed. Automatic runtime audit emission remains a separately documented project follow-up; this acceptance does not invent audit events or approve a policy change. The authorization contract file still labels itself proposed, so reviewers should align documentation with the final implementation before closure.
