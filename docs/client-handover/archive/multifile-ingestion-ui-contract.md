> Historical team document; retained for traceability, not the current runtime contract. See the pinned release and Swagger for implemented behavior.

# Multi-file ingestion: proposed UI/API response contract

Status: **Proposal for team agreement; not yet implemented**.

## Scenario
An ADMIN submits `results.csv` and `variants.tsv` in one request. A single parent ingestion ID groups two upload items. The CSV finishes; the TSV fails after batch 2 is committed. Retrying must queue only the TSV's existing child job, retaining the committed checkpoint and cumulative counts. The completed CSV is not rerun.

## Example parent status response
All identifiers and numbers below are illustrative. Real processing job IDs use UUIDs.

```json
{
  "parent_job_id": "batch-001",
  "status": "partially_failed",
  "file_counts": {"total": 2, "completed": 1, "failed": 1, "pending": 0},
  "totals": {"processed_records": 1400, "accepted_records": 1340, "rejected_records": 60, "skipped_records": 0, "error_count": 60},
  "files": [
    {
      "upload_item_id": "item-001",
      "file_id": 101,
      "job_id": "job-csv-001",
      "filename": "results.csv",
      "source": "local",
      "status": "completed",
      "counts": {"total_records": 1000, "processed_records": 1000, "accepted_records": 950, "rejected_records": 50, "skipped_records": 0, "error_count": 50},
      "checkpoint": null,
      "action": null
    },
    {
      "upload_item_id": "item-002",
      "file_id": 102,
      "job_id": "job-tsv-002",
      "filename": "variants.tsv",
      "source": "local",
      "status": "failed",
      "counts": {"total_records": 800, "processed_records": 400, "accepted_records": 390, "rejected_records": 10, "skipped_records": 0, "error_count": 10},
      "checkpoint": {"batch_number": 2, "last_record_index": 400},
      "error": {"code": "PROCESSING_FAILED", "message": "Processing stopped. You can resume from the last committed batch."},
      "action": {"type": "retry_processing", "label": "Retry processing", "enabled": true, "method": "POST", "endpoint": "/api/v1/ingestions/job-tsv-002/retry"}
    }
  ]
}
```

The `total_records` for a failed file is only an estimate/known count if the parser has determined it; never use it to represent committed processing. Parent committed totals are proposed to sum each **distinct linked ingestion job once per submission**, using its cumulative counters, not retry attempts or checkpoint history (Pallavi confirmation pending). Retrieval failures contribute zero rows but count as selected files. `error_count` may differ from `rejected_records` because a record can have multiple validation errors.

## Drive failure before file storage

Persist a parent-linked upload-item/attempt record *before* fetching or storing a Drive file. If storage fails, the UI can still show the attempted filename, stable `upload_item_id`, sanitized error and retry-upload action. Do not invent a `file_id` or `job_id` before the respective rows exist.

```json
{
  "upload_item_id": "item-003",
  "file_id": null,
  "job_id": null,
  "filename": "drive-results.csv",
  "source": "google_drive",
  "status": "storage_failed",
  "counts": {"total_records": 0, "processed_records": 0, "accepted_records": 0, "rejected_records": 0, "skipped_records": 0, "error_count": 0},
  "checkpoint": null,
  "error": {"code": "DRIVE_STORAGE_FAILED", "message": "Unable to store this Drive file. Please retry."},
  "action": {"type": "retry_storage", "label": "Retry storage", "enabled": true, "upload_item_id": "item-003"}
}
```

`retry_storage` is a **proposed new action**, not the existing ingestion retry endpoint. It must re-fetch/re-store the source safely with authorization and idempotency checks. If a Drive file cannot be identified or re-accessed, the UI should instead ask the admin to reselect/reconnect it.


## Two Google Drive files: one completes, one lacks access

**Requested team example:** A user selects two Google Drive files in one parent operation. File A is retrieved, stored and ingested successfully. File B cannot be retrieved because the user does not have access. The second file has a persistent upload-item ID but **no file asset ID or ingestion job ID**. This is a proposed UI/API response, not an implemented endpoint. Example IDs and counts are illustrative; real ingestion job IDs are UUIDs.

```json
{
  "parent_job_id": "parent-drive-001",
  "status": "partially_failed",
  "file_counts": {"total": 2, "completed": 1, "failed": 1, "pending": 0},
  "totals": {
    "processed_records": 1000,
    "accepted_records": 950,
    "rejected_records": 50,
    "skipped_records": 0,
    "error_count": 50
  },
  "files": [
    {
      "upload_item_id": "drive-item-A",
      "source": "google_drive",
      "filename": "fileA.csv",
      "file_id": 101,
      "job_id": "example-uuid-for-file-A",
      "status": "completed",
      "counts": {
        "total_records": 1000,
        "processed_records": 1000,
        "accepted_records": 950,
        "rejected_records": 50,
        "skipped_records": 0,
        "error_count": 50
      },
      "error": null,
      "action": null
    },
    {
      "upload_item_id": "drive-item-B",
      "source": "google_drive",
      "filename": "fileB.csv",
      "file_id": null,
      "job_id": null,
      "status": "retrieval_failed",
      "counts": {
        "total_records": 0,
        "processed_records": 0,
        "accepted_records": 0,
        "rejected_records": 0,
        "skipped_records": 0,
        "error_count": 0
      },
      "error": {
        "code": "FILE_ACCESS_DENIED",
        "message": "You don't have permission to access this Google Drive file."
      },
      "action": {
        "type": "request_access_or_choose_another_file",
        "label": "Request access or choose another file",
        "enabled": true
      }
    }
  ]
}
```

**UI:** Display File A as completed, with its existing file ID and child job ID. Display File B as **Can't access file** with the action **Request access or choose another file**. Do not offer **Retry processing** for File B because no ingestion job exists. After the user gains access, a new retrieval attempt can be made under the stable upload-item ID; file/job IDs are populated only after the corresponding records exist. File A remains untouched.

**Drive error-code mapping requested by the team (Ankush to confirm importer behavior):**
- `AUTH_EXPIRED` → `{"type":"reconnect_google","label":"Reconnect Google","enabled":true}`
- `AUTH_REVOKED` → `{"type":"reconnect_google","label":"Reconnect Google","enabled":true}`
- `FILE_ACCESS_DENIED` → `{"type":"request_access_or_choose_another_file","label":"Request access or choose another file","enabled":true}`
- `DOWNLOAD_TEMPORARY_FAILURE` → `{"type":"retry_retrieval","label":"Retry download","enabled":true}`
- `FILE_NOT_FOUND` → `{"type":"choose_another_file","label":"Choose another file","enabled":true}`
- `DRIVE_STORAGE_FAILED` (after retrieval) → `{"type":"retry_storage","label":"Retry storage","enabled":true}`

**Unified action structure:** Every file uses `"action": null` or `"action": {"type": "...", "label": "...", "enabled": true}`. Optional `method`, `endpoint`, and `upload_item_id` fields apply only when relevant. The retrieval/storage action types are proposed UI contracts, not implemented endpoints.

These codes and actions are **proposals**, not verified existing importer outputs. Keep raw Drive/provider errors out of user-facing messages. A retrieval retry is different from the existing `/api/v1/ingestions/{job_id}/retry` processing retry, which requires a created failed ingestion job.

**Parent totals/status:** The example shows `partially_failed` and aggregate counts from File A alone; File B contributes zero committed records. Pallavi must confirm distinct linked job aggregation once per submission, including after retry, and zero rows for retrieval failures. Avoid double-counting a reused job or retry attempt.

## UI behavior
- Display parent ID, parent status, total/completed/failed/pending file counts and committed aggregate record counters, including `skipped_records`.
- For each file show filename, source (`local` or `google_drive`), upload-item ID, file ID (when stored), processing job ID (when created), status, committed counts including `skipped_records`, checkpoint, safe error message, and contextual `action`.
- On failed processing show **Retry processing** only for that failed job. On retrieval failure show the error-specific action; on post-retrieval storage failure show **Retry storage**, not **Retry processing**.
- On retrieval retry use the schema and target-profile versions saved on the stable file-result record. On processing retry preserve the existing child job ID, checkpoint and committed counters; transition that child to `queued`, then `running`; recompute parent status. Disable duplicate retry while queued/running.
- Keep completed children unchanged; never reset parent totals on retry.

## Parent status aggregation (proposed)
- `completed`: every upload item is `completed` or `completed_with_errors` (optionally distinguish `completed_with_errors` in the parent).
- `partially_failed`: at least one item is terminally successful and at least one is `failed`, `retrieval_failed`, or `storage_failed`, with no active items.
- `failed`: all items have a terminal failure (`failed`, `retrieval_failed`, or `storage_failed`), with no active items.
- `processing`: any child is queued/running/processing, including after retry; UI may separately show failed sibling counts.
- `pending`: none has started.
- Mixed terminal outcomes not covered above (e.g. success plus cancellation, if introduced) require an explicit policy.

Do not equate validation rejections in `completed_with_errors` with infrastructure/job failure.

## Existing code and decisions
- `backend/app/models/database_models.py`: `file_assets.id` is an integer; `ingestion_jobs.job_id` is UUID; each ingestion job has non-null `file_id`; `job_checkpoints` belongs to a job. Therefore pre-storage failure **cannot** be represented as an existing ingestion job.
- `backend/app/schemas/async_ingestion.py`: existing single-job status already includes job ID, status and total/processed/accepted/rejected/error counters.
- `backend/app/api/ingestions.py`: existing ADMIN-only `POST /api/v1/ingestions/{job_id}/retry` queues a failed child job.
- `backend/app/services/checkpoint_service.py`: `prepare_job_retry` preserves the last checkpoint; `get_latest_checkpoint` retrieves it.
- Required backend agreement: submission UUID as `parent_job_id`, stable file-result UUID as `upload_item_id`, integer FileAsset ID as `file_id`, existing ingestion job UUID as `job_id`, parent read response, aggregation confirmation from Pallavi, saved schema/target-profile versions, and authorization policy.
- This document is an example contract only; no DB migrations, endpoints, or UI components are implemented by this change.
