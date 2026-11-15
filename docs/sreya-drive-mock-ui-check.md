# Mock Drive parent-status UI check (before the Drive API is mounted)

Run on a **local-only** browser instance of the CS-45 UI (localhost or 127.0.0.1), with an authenticated admin session and the browser developer console open. This fixture exercises the real status panel, not Drive retrieval.

The Drive API route is **proposed**, not final: `POST /api/files/submissions/drive`. Mayur/Ankush must confirm its request/response shape and mount it before real integration. The frontend intentionally disables submission until an authenticated deployment configuration supplies a confirmed `submission_endpoint`.

Paste the following in the local browser console to inject a sample parent response. The UI will also try to refresh the parent via GET; until the parent endpoint is mounted, that request may fail, but the mock result remains visible.

```js
window.dispatchEvent(new CustomEvent("cs45:test-drive-submission", {
  detail: {
    parent_job_id: "11111111-1111-4111-8111-111111111111",
    status: "partially_failed",
    file_counts: {total: 2, completed: 1, failed: 1, pending: 0, processing: 0},
    totals: {processed_records: 2, accepted_records: 2, rejected_records: 0, skipped_records: 0},
    files: [
      {upload_item_id: "item-success", filename: "accessible.csv", source: "google_drive",
       file_id: 17, job_id: "22222222-2222-4222-8222-222222222222",
       status: "completed", counts: {processed_records: 2, accepted_records: 2, rejected_records: 0, skipped_records: 0}},
      {upload_item_id: "item-failure", filename: "inaccessible.csv", source: "google_drive",
       file_id: null, job_id: null, status: "retrieval_failed",
       error: {code: "FILE_ACCESS_DENIED"},
       action: {type: "request_access", label: "Request access or choose another file", enabled: false}}
    ]
  }
}));
```

Expected UI:
- Parent ID and aggregated totals appear in the existing multi-file status panel.
- Accessible file remains completed with the same job ID.
- Inaccessible file displays `FILE_ACCESS_DENIED` and access guidance; **no processing retry** is offered without a job ID.
- No Google Drive import is attempted by this fixture.

After the real API is available, test the separate **processing failure** case: retry only the failed child via `POST /api/v1/ingestions/{job_id}/retry`, refresh `GET /api/files/submissions/{parent_job_id}`, and confirm the successful sibling's job ID and counts remain unchanged. Pallavi must independently validate the parent totals.

Security note: do not paste real OAuth tokens, API keys or private Drive file IDs into fixtures or team chat.
