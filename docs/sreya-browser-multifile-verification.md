# Browser multi-file UI: independent verification checklist

Scope: frontend work in Draft PR #61. This checklist is **not** evidence of a completed live test.

## Already implemented in PR #61
- Multiple local file selection and one parent submission request to `POST /api/files/submissions`.
- Per-file source schema and target-profile version dropdowns, serialized in the same order as `files`.
- Conservative client validation for supported extensions, non-empty files and a 10 MiB fallback size limit (the backend remains authoritative).
- Render parent submission ID and each returned upload-item ID, file ID, job ID, status and safe error message.
- Refresh child ingestion job statuses with `GET /api/v1/ingestions/{job_id}`.
- Retry a failed processing child with `POST /api/v1/ingestions/{job_id}/retry`; no fake retry for pre-storage failures.
- Browser text is inserted via `textContent`, not untrusted HTML.

## Manual checks when backend is integrated
1. Log in as ADMIN; select two local files; select and verify schema/profile version for **each** file; submit once.
2. Inspect the multipart request: two `files` parts and `file_options` array with exactly two entries, ordered to match files.
3. Confirm parent UUID and stable file-result UUIDs are shown. File ID and job ID may be null for intake failures.
4. Refresh statuses; verify completed child stays completed and failed child shows a processing retry only when a job ID exists.
5. Retry failed child; verify only that job is requeued, its checkpoint remains intact, and final parent totals count distinct jobs once.
6. Repeat with Google Picker: accessible and inaccessible Drive files, expired/revoked auth, temporary download failure, missing file and storage failure.
7. Reload page and verify server parent status/retry actions are restored once the parent endpoint is available.
8. Verify auth/session expiry, invalid extension, empty file, oversized file, inaccessible schema/profile, and backend rejection.

## Backend dependencies
- Mayur/Pallavi: integrated parent status endpoint and aggregation rules.
- Ankush/Mayur: authenticated Drive submission endpoint and response contract.
- Diksha/Aditya: Google OAuth/Picker deployment configuration and team test environment.

**Known limitation:** This PR does not yet provide real Google Picker or parent-status refresh. A separate UI integration pass is required once the routes/configuration are confirmed. Do not claim end-to-end validation until tested on the team's candidate SHA.
