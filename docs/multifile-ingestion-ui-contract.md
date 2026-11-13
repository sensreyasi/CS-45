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
  "totals": {"processed_records": 1400, "accepted_records": 1340, "rejected_records": 60, "error_count": 60},
  "files": [
    {
      "upload_item_id": "item-001",
      "file_id": 101,
      "job_id": "job-csv-001",
      "filename": "results.csv",
      "source": "upload",
      "status": "completed",
      "counts": {"total_records": 1000, "processed_records": 1000, "accepted_records": 950, "rejected_records": 50, "error_count": 50},
      "checkpoint": null,
      "retry": null
    },
    {
      "upload_item_id": "item-002",
      "file_id": 102,
      "job_id": "job-tsv-002",
      "filename": "variants.tsv",
      "source": "upload",
      "status": "failed",
      "counts": {"total_records": 800, "processed_records": 400, "accepted_records": 390, "rejected_records": 10, "error_count": 10},
      "checkpoint": {"batch_number": 2, "last_record_index": 400},
      "error": {"code": "PROCESSING_FAILED", "message": "Processing stopped. You can resume from the last committed batch."},
      "retry": {"enabled": true, "label": "Retry file", "method": "POST", "endpoint": "/api/v1/ingestions/job-tsv-002/retry"}
    }
  ]
}
```

The `total_records` for a failed file is only an estimate/known count if the parser has determined it; never use it to represent committed processing. Parent committed totals sum each child job's **cumulative** counters once, not retry attempts or checkpoint history. `error_count` may differ from `rejected_records` because a record can have multiple validation errors.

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
  "counts": {"total_records": 0, "processed_records": 0, "accepted_records": 0, "rejected_records": 0, "error_count": 0},
  "checkpoint": null,
  "error": {"code": "DRIVE_STORAGE_FAILED", "message": "Unable to store this Drive file. Please retry."},
  "retry": {"enabled": true, "label": "Retry upload", "action": "retry_upload", "upload_item_id": "item-003"}
}
```

`retry_upload` is a **proposed new action**, not the existing ingestion retry endpoint. It must re-fetch/re-store the source safely with authorization and idempotency checks. If a Drive file cannot be identified or re-accessed, the UI should instead ask the admin to reselect/reconnect it.

## UI behavior
- Display parent ID, parent status, total/completed/failed/pending file counts and committed aggregate record counters.
- For each file show filename, upload-item ID, file ID (when stored), processing job ID (when created), status, committed counts, checkpoint, safe error message, and contextual action.
- On failed processing show **Retry file** only for that failed job. On pre-storage failure show **Retry upload**, not **Retry processing**.
- On retry preserve the child job ID and committed counters; transition that child to `queued`, then `running`; recompute parent status. Disable duplicate retry while queued/running.
- Keep completed children unchanged; never reset parent totals on retry.

## Parent status aggregation (proposed)
- `completed`: every upload item is `completed` or `completed_with_errors` (optionally distinguish `completed_with_errors` in the parent).
- `partially_failed`: at least one item is terminally successful and at least one is `failed` or `storage_failed`, with no active items.
- `failed`: all items have failed, with no active items.
- `processing`: any child is queued/running/processing, including after retry; UI may separately show failed sibling counts.
- `pending`: none has started.
- Mixed terminal outcomes not covered above (e.g. success plus cancellation, if introduced) require an explicit policy.

Do not equate validation rejections in `completed_with_errors` with infrastructure/job failure.

## Existing code and decisions
- `backend/app/models/database_models.py`: `file_assets.id` is an integer; `ingestion_jobs.job_id` is UUID; each ingestion job has non-null `file_id`; `job_checkpoints` belongs to a job. Therefore pre-storage failure **cannot** be represented as an existing ingestion job.
- `backend/app/schemas/async_ingestion.py`: existing single-job status already includes job ID, status and total/processed/accepted/rejected/error counters.
- `backend/app/api/ingestions.py`: existing ADMIN-only `POST /api/v1/ingestions/{job_id}/retry` queues a failed child job.
- `backend/app/services/checkpoint_service.py`: `prepare_job_retry` preserves the last checkpoint; `get_latest_checkpoint` retrieves it.
- Required backend agreement: new parent and upload-item persistence, parent read response, parent-status precedence, Drive pre-storage retry action, and the authorization policy.
- This document is an example contract only; no DB migrations, endpoints, or UI components are implemented by this change.
