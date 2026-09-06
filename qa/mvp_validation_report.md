# CS-45 MVP QA Validation Report

## Validation Snapshot

* Date: 6 September 2026
* Branch: `feature/qa-docs-integration`
* Base branch: `integration/mvp`
* Scope: Secure end-to-end CSV ingestion MVP

## Workflow Verified

```text
CSV upload
→ upload security validation
→ CSV parsing
→ record validation
→ PostgreSQL persistence
→ ingestion summary
```

## Automated Test Results

* Full automated test suite: **59 passed**
* Record-validator tests: **15 passed**
* API tests: **10 passed**
* File-security tests: **24 passed**
* Known non-blocking warning: Starlette `TestClient` dependency deprecation

## Acceptance Criteria Results

| Criterion | Verification                                      | Status |
| --------- | ------------------------------------------------- | ------ |
| AC-001    | Valid CSV accepted and processed                  | Passed |
| AC-002    | Empty CSV rejected                                | Passed |
| AC-003    | Missing required columns reported                 | Passed |
| AC-004    | Non-integer position rejected                     | Passed |
| AC-005    | Zero position rejected                            | Passed |
| AC-006    | Negative position rejected                        | Passed |
| AC-007    | Valid p-value accepted                            | Passed |
| AC-008    | P-value greater than one rejected                 | Passed |
| AC-009    | Negative p-value rejected                         | Passed |
| AC-010    | Non-numeric p-value rejected                      | Passed |
| AC-011    | Missing variant ID rejected                       | Passed |
| AC-012    | Missing chromosome rejected                       | Passed |
| AC-013    | Invalid file extension rejected                   | Passed |
| AC-014    | Clear record-rejection reasons produced           | Passed |
| AC-015    | Unsupported content type returns HTTP 415         | Passed |
| AC-016    | File larger than 10 MiB returns HTTP 413          | Passed |
| AC-017    | Binary content renamed as CSV rejected            | Passed |
| AC-018    | Unsafe filename converted to randomized safe name | Passed |
| AC-019    | Complete ingestion result persisted in PostgreSQL | Passed |

## Runtime Verification

* FastAPI Docker container reached healthy status.
* PostgreSQL Docker container reached healthy status.
* `GET /health` returned HTTP 200.
* PostgreSQL is bound only to `127.0.0.1`.
* FastAPI is bound only to `127.0.0.1`.
* A PostgreSQL password must be supplied through `.env`.

## End-to-End Demonstration

The mixed sample CSV produced:

* Total records: **8**
* Accepted records: **4**
* Rejected records: **4**
* Job status: **completed**

The returned API job ID was found in PostgreSQL with:

* Original filename
* Randomized safe stored filename
* File size
* 64-character SHA-256 checksum
* Correct ingestion status and record counts

## Security Verification

* Non-CSV extensions are rejected.
* Unsupported content types are rejected.
* Empty files are rejected.
* Files larger than 10 MiB are rejected.
* Binary content disguised as CSV is rejected.
* Invalid UTF-8 content is rejected.
* Unsafe filenames are sanitized and randomized.
* Database and backend ports are restricted to localhost.
* No real password or `.env` file is committed.
* The backend container runs as a non-root user.

## Remaining Approval Activities

* Independent team code review
* Review remaining threat-model and security documentation
* Conduct the pre-client demonstration
* Obtain approval for PR #5
* Merge `integration/mvp` into `main` only after approval

## Known MVP Limitations

* Only CSV files are supported.
* Validation uses the prototype scientific schema.
* Processing is synchronous.
* Duplicate rows are currently processed independently.
* Authentication and role-based access control are not implemented.
* TLS and public production deployment are not configured.
* Asynchronous workers, frontend UI and cloud deployment are outside the current backend MVP.

## Overall Result

The secure backend ingestion MVP satisfies the defined functional and QA acceptance criteria and is ready for team review and a local pre-client demonstration. It should not yet be described as production-ready or publicly deployed.
