# Database Design and Week 6 Persistence

## Overview

The CS-45 PostgreSQL component stores dataset registration, dataset versions,
source-file metadata, ingestion jobs, accepted and rejected records,
structured validation errors, retry checkpoints, provenance and audit events.

PostgreSQL runs locally through Docker Compose. SQLAlchemy provides the Python
models and persistence services. Alembic manages additive schema changes.

The Week 6 migration extends the working Week 5 database without rebuilding or
discarding existing data.

## Compatibility decision

The project continues to use the existing `file_assets` table rather than
renaming it to `source_files`. It represents the source-file entity described
in the Week 6 task while preserving compatibility with the existing API,
storage implementation and Week 5 data.

The legacy `rejected_records.error_reason` field is also retained. New
structured reasons are stored in `validation_errors`.

## Entity relationships

```mermaid
erDiagram
    DATASETS ||--o{ DATASET_VERSIONS : has
    DATASETS ||--o{ FILE_ASSETS : contains
    DATASET_VERSIONS o|--o{ FILE_ASSETS : identifies
    FILE_ASSETS ||--o{ INGESTION_JOBS : processed_by
    INGESTION_JOBS ||--o{ ACCEPTED_RECORDS : produces
    INGESTION_JOBS ||--o{ REJECTED_RECORDS : produces
    INGESTION_JOBS ||--o{ JOB_CHECKPOINTS : records
    INGESTION_JOBS ||--o{ VALIDATION_ERRORS : reports
    REJECTED_RECORDS o|--o{ VALIDATION_ERRORS : explains
    INGESTION_JOBS o|--o{ AUDIT_EVENTS : referenced_by

    DATASETS {
        integer id PK
        string name
        text description
        string owner
        timestamp created_at
    }

    DATASET_VERSIONS {
        integer id PK
        integer dataset_id FK
        integer version_number
        string checksum_sha256
        timestamp created_at
    }

    FILE_ASSETS {
        integer id PK
        integer dataset_id FK
        integer dataset_version_id FK
        string original_filename
        string stored_filename
        bigint file_size
        string checksum_sha256
        string source_format
        string parser_version
        timestamp uploaded_at
    }

    INGESTION_JOBS {
        uuid job_id PK
        integer file_id FK
        string status
        integer total_records
        integer processed_records
        integer accepted_records
        integer rejected_records
        integer error_count
        integer current_batch
        integer retry_count
        jsonb validation_config
        text accepted_output_location
        text rejected_output_location
        timestamp created_at
        timestamp started_at
        timestamp completed_at
        text error_message
    }

    ACCEPTED_RECORDS {
        integer id PK
        uuid job_id FK
        integer row_number
        integer source_line
        integer batch_number
        jsonb record_data
        timestamp created_at
    }

    REJECTED_RECORDS {
        integer id PK
        uuid job_id FK
        integer row_number
        integer source_line
        integer batch_number
        jsonb record_data
        text error_reason
        timestamp created_at
    }

    JOB_CHECKPOINTS {
        integer id PK
        uuid job_id FK
        integer batch_number
        integer last_record_index
        integer last_source_line
        integer processed_records
        integer accepted_records
        integer rejected_records
        integer error_count
        timestamp created_at
        timestamp updated_at
    }

    VALIDATION_ERRORS {
        bigint id PK
        uuid job_id FK
        integer rejected_record_id FK
        integer record_index
        integer source_line
        string field_path
        string reason_code
        text message
        text value_preview
        string error_key
        timestamp created_at
    }

    AUDIT_EVENTS {
        bigint id PK
        uuid job_id FK
        string actor
        string action
        jsonb event_details
        timestamp created_at
    }
```

## Table responsibilities

### datasets

Represents a logical scientific dataset. The optional `owner` field supports
future ownership and access-control integration.

### dataset_versions

Stores ordered versions of a dataset. Version numbers begin at one and are
unique within a dataset.

Repeating the same dataset and SHA-256 checksum returns the existing version.
A different checksum creates the next version.

### file_assets

Stores source-file metadata:

- Original filename
- Controlled storage reference
- File size
- SHA-256 checksum
- Source format
- Parser version
- Upload timestamp
- Optional dataset-version relationship

Supported source-format labels are:

- `csv`
- `json`
- `ndjson`

A normal JSON document must not be silently classified as NDJSON.

### ingestion_jobs

Tracks asynchronous processing, progress, retry state, validation
configuration and accepted/rejected output locations.

Supported statuses are:

- `received`
- `queued`
- `running`
- `processing`
- `completed`
- `completed_with_errors`
- `failed`

The `job_id` is a PostgreSQL UUID represented as a UUID string by the Python
service interfaces.

### accepted_records

Stores records that passed validation. `row_number` is the stable logical
record identity. `source_line` stores a physical source location when the
format supplies one. `batch_number` identifies the transaction that committed
the record.

The combination of `job_id` and `row_number` is unique.

### rejected_records

Stores one row per rejected source record. The table retains the legacy
`error_reason` summary for Week 5 compatibility.

The combination of `job_id` and `row_number` is unique.

### validation_errors

Stores individual structured reasons associated with rejected records.

Each reason can include:

- Stable record index
- Physical source line
- Nested `field_path`
- Stable `reason_code`
- User-readable message
- Bounded `value_preview`
- Deterministic `error_key`

One rejected record may have multiple validation errors.

### job_checkpoints

Stores cumulative progress after a successfully committed batch.

The combination of `job_id` and `batch_number` is unique. Batch numbers must
be sequential. An identical replay returns the existing checkpoint, while a
conflicting replay is rejected.

### audit_events

Stores who performed an action, which action occurred, optional job context,
additional JSON-compatible details and the event timestamp.

Audit events survive ingestion-job deletion. PostgreSQL sets the relational
`job_id` to `NULL`, while the audit service retains the original job UUID as
`event_details.target_job_id`.

## Count rules

The following invariants apply to job and checkpoint counts:

```text
processed_records = accepted_records + rejected_records
error_count >= rejected_records
```

A record with two validation failures produces:

```text
rejected_records = 1
error_count = 2
```

Rejected-record count and validation-error count must not be treated as the
same value.

## Safe batch transaction

The worker-facing batch persistence contract performs the following actions
inside one PostgreSQL transaction:

```mermaid
flowchart TD
    A["Receive completed batch"] --> B["Validate record identities"]
    B --> C["Stage accepted records"]
    C --> D["Stage rejected records and errors"]
    D --> E["Update cumulative job counts"]
    E --> F["Create checkpoint"]
    F --> G["Commit transaction"]
```

If any step fails, the transaction rolls back. A checkpoint therefore cannot
exist without its corresponding database records, and staged records cannot
remain after a failed checkpoint commit.

## Persistence service interfaces

| Service | Main functions | Purpose |
|---|---|---|
| `database_service.py` | `create_dataset`, `create_file_asset`, `create_ingestion_job`, `get_ingestion_job` | Baseline dataset, file and job compatibility |
| `provenance_service.py` | `create_dataset_version`, `attach_file_provenance`, `get_ingestion_provenance`, `list_dataset_versions` | Dataset version and source provenance |
| `checkpoint_service.py` | `update_job_status`, `update_job_progress`, `save_checkpoint`, `get_latest_checkpoint`, `prepare_job_retry`, `set_job_result_locations` | Job progress and retry state |
| `rejection_service.py` | `save_structured_rejection`, `save_structured_rejections`, `get_rejection_page`, `get_validation_error_count` | Structured rejection persistence and bounded queries |
| `audit_service.py` | `record_audit_event`, `get_audit_event`, `get_audit_event_page` | Durable audit persistence and retrieval |
| `batch_persistence_service.py` | `commit_ingestion_batch` | Atomic accepted/rejected/error/checkpoint commit |

The original Week 5 functions remain available for CSV regression
compatibility.

## Minimum provenance available per ingestion

The schema and services can associate an ingestion with:

- Dataset ID
- Dataset version
- Job ID
- Original filename
- SHA-256 checksum
- Controlled storage reference
- Upload timestamp
- Source format
- Parser version
- Validation configuration
- Processing status and counts
- Accepted output location
- Rejected output location

## Schema migration

The Week 6 migration is:

```text
a1352cd1a644_add_week_6_provenance_and_checkpoints.py
```

Its parent revision is:

```text
06a66b5e483e
```

Apply all migrations from the `backend` directory:

```bash
alembic upgrade head
```

Show the active revision:

```bash
alembic current
```

Expected Week 6 revision:

```text
a1352cd1a644 (head)
```

Migration downgrade testing must be performed against an isolated test
database, not the shared development database.

## Automated tests

Run all backend tests from `backend`:

```bash
python -m pytest -q
```

The Mayur branch currently passes 94 tests. Coverage includes:

- Existing CSV database regression
- Dataset-version creation and duplicate detection
- JSON and NDJSON provenance metadata
- Job statuses and processing counts
- Sequential checkpoints
- Retry checkpoint preservation
- Structured errors and multiple reasons per record
- Bounded rejection pagination
- Audit persistence and job-deletion survival
- Atomic batch persistence
- Identical batch replay
- Conflicting replay rejection
- Transaction rollback

The existing Starlette TestClient deprecation warning is unrelated to the
Week 6 database implementation.

## Integration boundaries

Mayur owns:

- Models
- Alembic migration
- PostgreSQL relationships and constraints
- Provenance repositories
- Job/checkpoint persistence
- Structured rejection queries
- Audit persistence
- Atomic batch commit
- Database documentation

Integration consumers are responsible for:

- Sreya: HTTP routes, worker orchestration and UI/API serialization
- Pallavi: CSV, JSON and NDJSON readers and bounded batches
- Ankush: storage keys, raw/result objects and checksum calculation
- Ravi: validation rules, transformations and error meaning
- Diksha: authentication, authorization, safe responses and audit protection
- Aditya: PostgreSQL/Redis/Celery/MinIO runtime and CI
- Yuze: cross-component acceptance evidence

## Current limitations

The database component has passing repository-level tests, but the following
must not be reported as complete until team integration:

- Worker-to-database connection
- Reader-to-batch persistence connection
- Validator-to-structured-error connection
- Storage-to-provenance connection
- Rejection API and UI connection
- Endpoint access-control integration
- Full JSON/NDJSON client-data acceptance
- End-to-end retry interruption testing
