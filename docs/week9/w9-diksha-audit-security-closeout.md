# Week 9 Audit and Security Closeout

## Task

W9-DIK-06.4 — Integrate automatic runtime audit-event emission
W9-DIK-06.5 — Verify audit-data sanitisation and safe failure handling

Branch: `feature/week9-audit-security-closeout`
Integrated baseline: `fb77ad4`

## Outcome

The ingestion runtime now automatically emits persistent audit events for
security-relevant lifecycle changes. Existing audit storage, filtering and
sanitisation services are reused.

Audit failures are isolated from the primary ingestion result. An unavailable
audit writer is logged and rolled back without replacing a successful upload,
retry, recovery or worker result.

## Runtime events

| Event | Actor | Emission point |
| --- | --- | --- |
| `INGESTION_QUEUED` | Authenticated subject or `system` | New upload successfully submitted to Celery |
| `INGESTION_RETRIED` | Authenticated administrator | Failed job successfully resubmitted |
| `INGESTION_RECOVERED` | Authenticated administrator | Interrupted job successfully recovered |
| `INGESTION_STARTED` | `celery-worker` | Worker changes job status to processing |
| `INGESTION_COMPLETED` | `celery-worker` | Final status and record counts are persisted |
| `INGESTION_FAILED` | `celery-worker` | Safe failed status is persisted |

Duplicate upload reuse does not generate a false `INGESTION_QUEUED` event.
Rejected authorization, invalid job state, lock failure and Celery queue
failure do not generate successful retry or recovery events.

## Security controls

- Audit event details pass through the existing recursive sanitiser.
- Passwords, tokens, authorization headers, API keys, secrets, private keys
  and credential fields are removed before persistence.
- Worker failure events use the fixed reason code
  `WORKER_PROCESSING_FAILED`.
- Raw exceptions, broker details, storage errors and credential values are
  not included in audit payloads.
- API-triggered events identify the authenticated principal.
- Background processing uses the bounded actor value `celery-worker`.
- Audit events retain `target_job_id` for historical lookup after job
  deletion.

## Files changed

- `backend/app/services/runtime_audit_service.py`
- `backend/app/services/async_upload_service.py`
- `backend/app/api/ingestions.py`
- `backend/app/tasks/ingestion_tasks.py`
- `backend/tests/test_w9_runtime_audit.py`

## Verification

Full backend regression:

```text
602 passed, 5 skipped, 1 warning
