# Week 6 Persistence Integration Contract

## Purpose

This document defines the PostgreSQL interfaces supplied by Mayur’s Week 6
work. Other components should consume these public functions rather than
writing directly to database tables.

This contract covers:

- Dataset versions and provenance
- Asynchronous job state
- Accepted and rejected record persistence
- Structured validation errors
- Atomic batch checkpoints
- Retry state
- Result locations
- Audit events
- Bounded rejection queries

It does not define HTTP routes, file readers, validation meaning, storage
implementation, authentication or UI behaviour.

## Implementation status

Repository branch:

```text
feature/provenance-mayur
```

Week 6 Alembic revision:

```text
a1352cd1a644
```

Parent revision:

```text
06a66b5e483e
```

Repository-level test result before team integration:

```text
94 passed
```

This result covers the Mayur branch and does not claim that the full
cross-component workflow is integrated.

## Shared identifiers

### Job ID

All service functions accept `job_id` as a UUID string:

```python
job_id = "9bc4e1f0-1111-2222-3333-444444444444"
```

An invalid UUID raises `ValueError`.

### Record identity

`row_number` is the stable logical record index and starts at one.

`source_line` is optional. It records a physical source line where the reader
can provide one, especially for CSV and NDJSON.

### Batch identity

`batch_number` starts at one and must increase sequentially.

### Source formats

The provenance service accepts:

```text
csv
json
ndjson
```

The format value is stored in lowercase.

### Job statuses

The database supports:

```text
received
queued
running
processing
completed
completed_with_errors
failed
```

The persistence layer stores lowercase values. The API may serialize them
differently if its published response contract requires uppercase values.

## Count contract

The following rule must hold:

```text
processed_records = accepted_records + rejected_records
```

Validation-error count is separate:

```text
error_count >= rejected_records
```

Example:

```text
One rejected record with two reasons:
processed_records = 1
accepted_records = 0
rejected_records = 1
error_count = 2
```

## Database session

Service functions receive an SQLAlchemy `Session`:

```python
from app.database.connection import SessionLocal

database_session = SessionLocal()
```

The caller must close the session:

```python
try:
    ...
finally:
    database_session.close()
```

Public write functions commit successful changes and roll back if persistence
fails.

The worker should use `commit_ingestion_batch()` for completed batches. It
must not call the legacy accepted/rejected functions before calling the atomic
batch function.

## Dataset and job creation

Import:

```python
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    get_ingestion_job,
)
```

Create a dataset:

```python
dataset = create_dataset(
    database_session=database_session,
    name="Client genetics dataset",
    description="Locally uploaded scientific data",
)
```

Create source-file metadata:

```python
file_asset = create_file_asset(
    database_session=database_session,
    dataset_id=dataset.id,
    original_filename="sample.ndjson",
    stored_filename="temporary/sample.ndjson",
    file_size=12345,
    checksum_sha256=checksum_sha256,
)
```

Create a queued asynchronous job:

```python
ingestion_job = create_ingestion_job(
    database_session=database_session,
    job_id=job_id,
    file_id=file_asset.id,
    status="queued",
)
```

Retrieve a job:

```python
ingestion_job = get_ingestion_job(
    database_session=database_session,
    job_id=job_id,
)
```

`get_ingestion_job()` returns `None` when the UUID is valid but no matching job
exists.

## Dataset version and provenance contract

Import:

```python
from app.services.provenance_service import (
    attach_file_provenance,
    create_dataset_version,
    get_ingestion_provenance,
    list_dataset_versions,
)
```

### Create or retrieve a version

```python
dataset_version = create_dataset_version(
    database_session=database_session,
    dataset_id=dataset.id,
    checksum_sha256=checksum_sha256,
)
```

Optional explicit version number:

```python
dataset_version = create_dataset_version(
    database_session=database_session,
    dataset_id=dataset.id,
    checksum_sha256=checksum_sha256,
    version_number=1,
)
```

Behaviour:

| Condition | Result |
|---|---|
| Same dataset and same checksum | Existing version is returned |
| Same dataset and new checksum | Next version is created |
| New dataset | Version one is created |

Ankush remains responsible for calculating the SHA-256 checksum and deciding
whether the upload response should be reported as a duplicate.

### Attach source provenance

```python
file_asset = attach_file_provenance(
    database_session=database_session,
    file_id=file_asset.id,
    dataset_version_id=dataset_version.id,
    source_format="ndjson",
    parser_version="ndjson-v1",
    storage_reference=(
        f"raw/{dataset.id}/"
        f"{dataset_version.version_number}/sample.ndjson"
    ),
)
```

`storage_reference` must be a controlled object-storage key. It must not
contain a developer’s absolute host path or storage credentials.

### Retrieve provenance

```python
provenance = get_ingestion_provenance(
    database_session=database_session,
    job_id=job_id,
)
```

The returned dictionary provides safe ingestion traceability without
returning raw records, credentials or local host paths.

### List versions

```python
versions = list_dataset_versions(
    database_session=database_session,
    dataset_id=dataset.id,
)
```

Versions are returned in numerical order.

## Reader-to-persistence record envelope

Pallavi’s reader should supply batches containing plain Python dictionaries.

### Accepted record

```python
{
    "row_number": 1,
    "source_line": 2,
    "record_data": {
        "gene_id": "A1BG",
        "score": 0.82
    }
}
```

Accepted fields:

| Field | Required | Meaning |
|---|---:|---|
| `row_number` | Yes | Stable logical record index starting at one |
| `source_line` | No | Physical CSV/NDJSON source line |
| `record_data` | Yes | JSON-compatible accepted record |
| `batch_number` | No | If supplied, it must match the committed batch |

`record_index` may be supplied as an alias for `row_number`.

`record` may be supplied as an alias for `record_data`.

### Rejected record

```python
{
    "row_number": 2,
    "source_line": 3,
    "record_data": {
        "gene_id": "A2M",
        "score": -4
    },
    "errors": [
        {
            "field_path": "score",
            "reason_code": "MINIMUM_VALUE",
            "message": (
                "Value must be greater than or equal to zero"
            ),
            "value_preview": "-4"
        }
    ]
}
```

Rejected fields:

| Field | Required | Meaning |
|---|---:|---|
| `row_number` | Yes | Stable logical record index |
| `source_line` | No | Physical source line |
| `record_data` | Yes | Full rejected record stored in PostgreSQL |
| `errors` | Yes | Non-empty list of structured reasons |
| `batch_number` | No | If supplied, it must match the committed batch |

### Structured error object

| Field | Required | Limit or behaviour |
|---|---:|---|
| `field_path` | No | Maximum 500 characters; supports nested JSON paths |
| `reason_code` | Yes | Stable code, maximum 100 characters |
| `message` | Yes | User-readable explanation |
| `value_preview` | No | Truncated to 200 characters by persistence |

`code` may be supplied as an alias for `reason_code`.

Ravi owns the meaning and stability of reason codes and messages. The
persistence service stores the supplied structured errors and prevents the
same deterministic error from being inserted twice during replay.

The API must not automatically return full `record_data`. Sreya and Diksha
must map only the approved response fields.

## Atomic batch commit

Import:

```python
from app.services.batch_persistence_service import (
    BatchCommitResult,
    commit_ingestion_batch,
)
```

Call after one reader batch has been completely validated:

```python
result = commit_ingestion_batch(
    database_session=database_session,
    job_id=job_id,
    batch_number=1,
    last_record_index=1000,
    last_source_line=1001,
    accepted_records=accepted_records,
    rejected_records=rejected_records,
)
```

For normal JSON, `last_source_line` and individual `source_line` values may be
`None`.

The transaction commits together:

- Accepted rows
- Rejected rows
- Structured validation errors
- Cumulative accepted count
- Cumulative rejected-record count
- Cumulative error count
- Processed count
- Current batch number
- Checkpoint

Return type:

```python
BatchCommitResult(
    checkpoint=checkpoint,
    accepted_records=accepted_rows,
    rejected_records=rejected_rows,
    replayed=False,
)
```

When an identical completed batch is delivered again:

```python
result.replayed is True
```

No duplicate accepted row, rejected row, validation error or checkpoint is
created.

A conflicting replay raises `ValueError`.

### Required worker rule

The worker must treat the returned checkpoint as committed only after
`commit_ingestion_batch()` returns successfully.

Do not use this unsafe sequence:

```text
Save records and commit
Then save checkpoint separately
```

Use:

```text
commit_ingestion_batch()
```

This prevents a worker crash between record persistence and checkpoint
persistence.

## Standalone checkpoint and job functions

Import:

```python
from app.services.checkpoint_service import (
    get_latest_checkpoint,
    prepare_job_retry,
    save_checkpoint,
    set_job_result_locations,
    update_job_progress,
    update_job_status,
)
```

### Update status

```python
update_job_status(
    database_session=database_session,
    job_id=job_id,
    status="processing",
)
```

Failed status requires an error message:

```python
update_job_status(
    database_session=database_session,
    job_id=job_id,
    status="failed",
    error_message="Worker stopped before batch two",
)
```

### Retrieve the latest checkpoint

```python
checkpoint = get_latest_checkpoint(
    database_session=database_session,
    job_id=job_id,
)
```

The next reader batch should begin after:

```python
checkpoint.last_record_index
```

For a line-aware reader, it can also resume after:

```python
checkpoint.last_source_line
```

### Prepare retry

```python
retry_job = prepare_job_retry(
    database_session=database_session,
    job_id=job_id,
)
```

The job must currently be `failed`. This operation:

- Changes status to `queued`
- Increments `retry_count`
- Clears the previous terminal error
- Preserves committed rows and the latest checkpoint

### Store result locations

```python
set_job_result_locations(
    database_session=database_session,
    job_id=job_id,
    accepted_output_location=(
        f"accepted/{job_id}/accepted.ndjson"
    ),
    rejected_output_location=(
        f"rejected/{job_id}/rejected.ndjson"
    ),
)
```

These must be safe storage references supplied by Ankush’s storage service.

### Standalone `save_checkpoint`

`save_checkpoint()` remains available for repository tests and specialised
checkpoint-only use.

The real worker should prefer `commit_ingestion_batch()` because it commits
records and the checkpoint atomically.

## Structured rejection query

Import:

```python
from app.services.rejection_service import (
    get_rejection_page,
    get_validation_error_count,
    save_structured_rejection,
    save_structured_rejections,
)
```

The normal worker path should persist rejected records through
`commit_ingestion_batch()`.

The standalone save functions are available for repository use and isolated
integration:

```python
save_structured_rejection(
    database_session=database_session,
    job_id=job_id,
    row_number=12,
    source_line=13,
    batch_number=1,
    record_data=rejected_record,
    validation_errors=errors,
)
```

Retrieve a bounded page:

```python
records, total = get_rejection_page(
    database_session=database_session,
    job_id=job_id,
    limit=50,
    offset=0,
)
```

Rules:

- Default limit is 50.
- Maximum limit is 200.
- Offset must be non-negative.
- Records are ordered by `row_number`, then database ID.
- `total` counts rejected records, not validation errors.
- Each returned `RejectedRecord` has its `validation_errors` relationship
  loaded.

Retrieve the total number of structured reasons:

```python
error_count = get_validation_error_count(
    database_session=database_session,
    job_id=job_id,
)
```

Sreya’s API should serialize each error explicitly and must retain pagination.

## Audit-event contract

Import:

```python
from app.services.audit_service import (
    get_audit_event,
    get_audit_event_page,
    record_audit_event,
)
```

Record a job-related event:

```python
audit_event = record_audit_event(
    database_session=database_session,
    actor=authenticated_user_identifier,
    action="INGESTION_RETRY_REQUESTED",
    job_id=job_id,
    event_details={
        "previous_status": "failed",
        "requested_status": "queued",
    },
)
```

Record a system event without a job:

```python
record_audit_event(
    database_session=database_session,
    actor="celery-worker",
    action="WORKER_STARTED",
    event_details={
        "worker_name": "local-worker",
    },
)
```

Retrieve a bounded audit page:

```python
events, total = get_audit_event_page(
    database_session=database_session,
    job_id=job_id,
    actor=authenticated_user_identifier,
    action="INGESTION_RETRY_REQUESTED",
    limit=50,
    offset=0,
)
```

Rules:

- Audit records are append-only through the service interface.
- Default limit is 50.
- Maximum limit is 200.
- Results are newest first.
- Details must contain JSON-compatible values.
- Passwords, tokens, cookies, authorization headers and credentials must
  never be supplied in `event_details`.
- Job-linked events remain available after the job is deleted.

Diksha owns the authenticated actor value, authorization checks and decisions
about which security actions require audit events.

## Teammate integration mapping

### Sreya

Use:

- `create_ingestion_job()` with `status="queued"`
- `get_ingestion_job()`
- `update_job_status()`
- `prepare_job_retry()`
- `get_rejection_page()`
- `get_ingestion_provenance()`

Sreya remains responsible for HTTP 202, status/retry/rejection routes,
pagination response schemas and the UI.

### Pallavi

Use:

- `get_latest_checkpoint()` before resuming
- `commit_ingestion_batch()` after validating each complete batch

Pallavi remains responsible for bounded CSV, JSON and NDJSON reading, logical
record indexes and physical source-line tracking.

### Ankush

Use:

- `create_dataset_version()`
- `attach_file_provenance()`
- `set_job_result_locations()`

Ankush remains responsible for SHA-256 calculation, duplicate response
decisions, MinIO keys, raw objects and accepted/rejected output objects.

### Ravi

Produce the structured `errors` list consumed by
`commit_ingestion_batch()`.

Ravi remains responsible for validation configuration, transformations,
field-path meaning, stable reason codes and accepted/rejected decisions.

### Diksha

Use:

- `record_audit_event()`
- `get_audit_event_page()`

Diksha remains responsible for endpoint authentication, roles, access scope,
safe API responses and protection of audit access.

### Aditya

No database code changes are required for this contract. The PostgreSQL,
Redis, Celery and MinIO runtime must make the same service interfaces
available to FastAPI and the worker.

### Yuze

Verify:

- Database counts match API counts.
- One record with two errors counts as one rejection and two errors.
- Identical batch replay creates no duplicates.
- Failed jobs resume after the latest checkpoint.
- Dataset versions match checksum behaviour.
- Pagination returns each reason once.
- CSV regression remains passing.

## Inputs required before final integration

Mayur’s independent implementation does not need to wait for other
components. Final integration needs these published teammate outputs:

| Owner | Required integration input |
|---|---|
| Sreya | Final job/status/retry/rejection endpoint and worker call locations |
| Pallavi | Final accepted/rejected batch envelope and resume behaviour |
| Ankush | Final checksum/version decision and storage-reference interface |
| Ravi | Final structured error fields, codes and count rules |
| Diksha | Final actor identity and security event call locations |
| Aditya | Working shared PostgreSQL/Celery runtime |
| Yuze | Acceptance fixtures and expected cross-component results |

## Current limitations

The following are deliberately not claimed as complete:

- Real Celery worker integration
- CSV/JSON/NDJSON reader integration
- Real validation-rule integration
- MinIO result transaction coordination
- Rejection HTTP endpoint serialization
- Rejection UI rendering
- Authentication and authorization integration
- Client-dataset end-to-end validation
- Browser acceptance testing
- Worker interruption and restart acceptance evidence

These items require the teammate components listed above.
