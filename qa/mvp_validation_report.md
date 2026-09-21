# CS-45 MVP QA Validation Report

## Validation Snapshot

* Date: 6 September 2026
* Validation branch: `feature/final-qa-closeout`
* Target branch: `integration/mvp`
* Scope: Secure end-to-end CSV ingestion MVP

## Workflow Verified

```text
Browser CSV upload
→ FastAPI upload endpoint
→ upload security validation
→ CSV parsing
→ record validation
→ PostgreSQL persistence
→ ingestion summary displayed in browser
```

## Automated Test Execution

| Test execution         |    Result |
| ---------------------- | --------: |
| API test module        | 11 passed |
| Record-validator tests | 15 passed |
| File-security tests    | 24 passed |
| Browser UI tests       |  3 passed |
| Full automated suite   | 63 passed |

Test environment:

* macOS
* Python 3.13.0
* pytest 9.1.1

The suite produced one known non-blocking Starlette `TestClient` dependency deprecation warning. No tests failed.

## Acceptance Criteria Results

| Criterion | Verification                                         | Status |
| --------- | ---------------------------------------------------- | ------ |
| AC-001    | Valid CSV accepted and processed                     | Passed |
| AC-002    | Empty CSV rejected                                   | Passed |
| AC-003    | Missing required columns reported                    | Passed |
| AC-004    | Non-integer position rejected                        | Passed |
| AC-005    | Zero position rejected                               | Passed |
| AC-006    | Negative position rejected                           | Passed |
| AC-007    | Valid p-value accepted                               | Passed |
| AC-008    | P-value greater than one rejected                    | Passed |
| AC-009    | Negative p-value rejected                            | Passed |
| AC-010    | Non-numeric p-value rejected                         | Passed |
| AC-011    | Missing variant ID rejected                          | Passed |
| AC-012    | Missing chromosome rejected                          | Passed |
| AC-013    | Invalid file extension rejected                      | Passed |
| AC-014    | Clear record-rejection reasons produced              | Passed |
| AC-015    | Unsupported content type returns HTTP 415            | Passed |
| AC-016    | File larger than 10 MiB returns HTTP 413             | Passed |
| AC-017    | Binary content renamed as CSV rejected               | Passed |
| AC-018    | Unsafe filename converted to randomized safe name    | Passed |
| AC-019    | Complete ingestion result persisted in PostgreSQL    | Passed |
| AC-020    | Upload request without a file returns HTTP 422       | Passed |
| AC-021    | Browser UI and static assets are served successfully | Passed |

## Runtime Verification

* FastAPI Docker container reached healthy status.
* PostgreSQL Docker container reached healthy status.
* `GET /health` returned HTTP 200.
* Browser demonstration UI returned HTTP 200.
* PostgreSQL is bound only to `127.0.0.1`.
* FastAPI is bound only to `127.0.0.1`.
* A PostgreSQL password must be supplied through `.env`.

## End-to-End Demonstration

Uploading `mixed_sample.csv` produced:

* Total records: **8**
* Accepted records: **4**
* Rejected records: **4**
* Job status: **completed**

The returned API job ID was verified in PostgreSQL with:

* Original filename
* Randomized safe stored filename
* File size
* 64-character SHA-256 checksum
* Ingestion status
* Accepted and rejected record counts
* Accepted record data
* Rejected record data and rejection reasons

## Defect Report

| Defect     | Description                                                                                       | Resolution                                                                                                                                                               | Status   |
| ---------- | ------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------- |
| BUG-UI-001 | After selecting a CSV, the browser displayed “Please select a file” when Process CSV was clicked. | Removed conflicting native required-field validation and retained JavaScript selected-file validation. The mixed sample was successfully processed after the correction. | Resolved |

No open defects blocking the local MVP demonstration were identified during the final regression test.

## Security Verification

* Non-CSV extensions are rejected.
* Unsupported content types are rejected.
* Missing and empty files are rejected.
* Files larger than 10 MiB are rejected.
* Binary content disguised as CSV is rejected.
* Invalid UTF-8 content is rejected.
* Unsafe filenames are sanitized and randomized.
* SHA-256 checksums are recorded.
* Database and backend ports are restricted to localhost.
* No real password or `.env` file is committed.
* The backend container runs as a non-root user.

## QA Summary

The complete local ingestion workflow has been verified through automated tests, Docker runtime checks, API requests, browser testing, and PostgreSQL persistence verification.

All 21 defined MVP acceptance criteria passed. The final automated regression result is **63 passed with no failures**. The resolved browser file-selection issue was retested successfully.

The MVP is suitable for a controlled local client demonstration. It must not be described as production-ready or publicly deployable.

## Remaining Approval Activities

* Complete independent team code review.
* Mark PR #5 as ready for review.
* Conduct the client demonstration.
* Obtain approval for PR #5.
* Merge `integration/mvp` into `main` only after approval.

## Known MVP Limitations

* Only CSV files are supported.
* Validation uses the prototype scientific schema.
* Processing is synchronous.
* A dataset is created automatically for each upload.
* Duplicate rows are processed independently.
* Authentication and role-based access control are not implemented.
* TLS and rate limiting are not configured.
* The PostgreSQL application role must be restricted before production use.
* The included frontend is a local demonstration UI rather than a complete administrative application.
* Asynchronous workers, cloud deployment, Google Drive ingestion, checkpointing, and retry processing are not implemented.

## Overall Result

The integrated CSV ingestion MVP satisfies the defined functional, security, persistence, UI, and QA acceptance criteria. It is ready for team review and a controlled local client demonstration.
