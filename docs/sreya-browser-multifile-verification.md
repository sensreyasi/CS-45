# Browser multi-file UI: independent verification checklist

Scope: frontend work in Draft PR #61. This checklist is **not** evidence of a completed live test.

## Already implemented in PR #61
- Multiple local file selection and one parent submission request to `POST /api/files/submissions`.
- Per-file source schema and target-profile version dropdowns, serialized in the same order as `files`.
- Conservative client validation for supported extensions, non-empty files and a 10 MiB fallback size limit (the backend remains authoritative).
- Render parent submission ID and each returned upload-item ID, file ID, job ID, status and safe error message.
- Refresh parent and per-file outcomes with `GET /api/files/submissions/{parent_job_id}`; poll active submissions every 4 seconds.
- Retry a failed processing child with `POST /api/v1/ingestions/{job_id}/retry`; no fake retry for pre-storage failures.
- Browser text is inserted via `textContent`, not untrusted HTML.

## Manual checks when backend is integrated
1. Log in as ADMIN; select two local files; select and verify schema/profile version for **each** file; submit once.
2. Inspect the multipart request: two `files` parts and `file_options` array with exactly two entries, ordered to match files.
3. Confirm parent UUID and stable file-result UUIDs are shown. File ID and job ID may be null for intake failures.
4. Refresh statuses; verify completed child stays completed and failed child shows a processing retry only when a job ID exists.
5. Retry failed child; verify only that job is requeued, its checkpoint remains intact, and final parent totals count distinct jobs once.
6. Repeat with Google Picker: accessible and inaccessible Drive files, expired/revoked auth, temporary download failure, missing file and storage failure.
7. Verify active submissions auto-refresh, terminal submissions stop polling, and manual refresh works after errors. Full-page reload restoration is not implemented.
8. Verify auth/session expiry, invalid extension, empty file, oversized file, inaccessible schema/profile, and backend rejection.

## Confirmed Picker backend contract (merged PR #66)
- Authenticated GET `/api/v1/google-picker/config` returns `api_key`, `app_id`, and `token_endpoint`.
- GET `/api/v1/google-picker/token` returns a short-lived `access_token` and `token_type`; missing/expired/revoked authorization returns HTTP 401 with `GOOGLE_RECONNECT_REQUIRED`.
- POST `/api/files/submissions/drive` accepts selected Drive IDs and pinned schema/profile versions.
- Frontend loads configuration after app login and never submits Google tokens as ingestion data.

## Remaining acceptance dependencies
- Aditya: deploy combined build with backend, worker fix, PR #61 and approved Google Cloud settings.
- Sreya/Michal: test real Picker, mixed accessible/inaccessible siblings, worker completion, reconnect handling and parent/child IDs.
- Automated JS tests and live browser tests must be reported separately from backend CI.

**Known limitations:** Live end-to-end acceptance is pending. Prior parent submissions are not restored after full page reload.

## Browser OAuth handoff
- Mode: Google Identity Services authorization-code popup (`google.accounts.oauth2.initCodeClient`, `ux_mode: "popup"`).
- Exact code-exchange `redirect_uri`: `postmessage` (not a browser callback URL).
- Requested scope: `https://www.googleapis.com/auth/drive.readonly`.
- `GET /api/v1/google-picker/config` also supplies public `oauth_client_id` (added in PR #61) from `GOOGLE_OAUTH_CLIENT_ID`.
- Browser posts `{authorization_code, redirect_uri: "postmessage"}` to `POST /api/auth/google/connection` with the signed-in app JWT. No refresh token is sent to or stored in the browser.
- Google Connect/Reconnect status comes from `GET /api/auth/google/connection`. Reconnect-required errors disable Picker until reconnected.
- Per-file local CSV/TSV target versions are fetched across all active profiles; changing the global single-upload profile does not overwrite file-specific selections.
- Live Google Cloud popup behavior and combined-build ingestion are still unverified.
