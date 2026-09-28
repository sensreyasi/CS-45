# Independent acceptance defect drafts

Tested application commit: `289614297011bf5dc6e5d3cc7a9152e09b72261f`.
These are local issue drafts, not published GitHub issues.

## Blocking: in-flight duplicate lookup excludes PROCESSING

Suggested owners: Ankush, with Mayur/Sreya reviewing integration.

Requirement: W8-04/W8-09 retain in-flight duplicate protection within the same authorized dataset scope.

Reproduction with real PostgreSQL, Redis, MinIO, backend and Celery:

1. Authenticate as the same ADMIN subject and upload 10,000 valid JSON or NDJSON records under a unique filename.
2. Observe PROCESSING and at least one committed batch.
3. Pause only the disposable worker container to keep that state stable.
4. Upload exactly the same bytes with the same filename and identity.
5. Resume the worker and wait for completion.

Expected: the same scoped job is reused; no second job/output set is created.
Actual: a second job is returned and both jobs finish. JSON and NDJSON reproduce the problem. A two-request concurrent JSON test also fails; the small NDJSON concurrency case passed on that run, demonstrating that the race depends on timing.

Evidence identifiers:

- JSON original `98936973-6ab2-4d50-bb4b-664a258d2ef7`; duplicate `91cff03e-d4ca-4dd9-8231-5a430ea3b457`.
- NDJSON original `babf55d8-a2c7-43f9-b002-87426e8ee147`; duplicate `a85349ac-899f-4c2e-88a5-1f21e64f4586`.

Code finding: `backend/app/services/dataset_scoped_duplicate_service.py:18` defines reusable states with `queued` and `running` but omits `processing`. The actual worker writes `processing` in `backend/app/tasks/ingestion_tasks.py:560`. A fix should cover this state while preserving owner scope, locking and failed-job retry semantics. Do not weaken the independent assertion to make acceptance pass.

Regression cases: `test_duplicate_while_original_is_processing[json]`, `[ndjson]`, and `test_scoped_duplicates_versions_and_concurrency[json]` in `backend/tests/acceptance_live.py`.

## Acceptance gap: NDJSON browser MIME is still rejected

Suggested owners: Ankush and Sreya.

Upload a valid `.ndjson` file with multipart content type `application/octet-stream`, as observed from the browser in the previous acceptance run. The latest main returns 415 with `UPLOAD-003: Unsupported content type: application/octet-stream`; explicit `application/x-ndjson` succeeds.

Expected: the supported local browser-upload workflow can accept valid NDJSON without disabling actual content validation. The latest independent run reproduced the MIME path over HTTP; it did not perform a new browser chooser interaction.

Code finding: the NDJSON MIME allowlist in `backend/app/services/file_security.py:32` does not include this browser fallback. Fix intake or normalize the browser upload MIME while retaining server-side safety checks. Confirm the intended supported browser contract and record any deferral explicitly rather than marking it passed.

Regression case: `test_browser_ndjson_mime` in `backend/tests/acceptance_live.py`.
