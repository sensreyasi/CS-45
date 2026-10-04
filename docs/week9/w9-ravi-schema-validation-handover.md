# W9-RAV-04 Schema-Driven Validation Closeout

## Status

- Task: W9-RAV-04 — Implement Schema-Driven Validation and Mapping Engine
- Branch: `feature/week9-schema-validation-closeout`
- Status: Implemented and locally verified
- Integrated baseline: `07da04e`

## Purpose

This change connects immutable Week 9 schema-configuration versions to the
format-neutral runtime validation engine.

The implementation preserves the legacy validation path for jobs that do not
select a schema-configuration version.

## Implemented capabilities

### Configuration-to-validator adapter

The adapter translates an immutable `SchemaConfigurationVersion` into the
existing runtime `ValidationConfig`.

It translates:

- required and nullable field definitions;
- source-to-target field mappings;
- string, integer, float and boolean target types;
- minimum and maximum numeric rules;
- whitespace trimming;
- blank-to-null conversion;
- configured type casting.

Unsupported rules, transformations and invalid field references fail before
record processing.

### Schema-driven validation

The runtime validator now supports the Week 9 reason codes:

- `MISSING_REQUIRED_FIELD`
- `UNEXPECTED_FIELD`
- `NULL_NOT_ALLOWED`
- `INVALID_TYPE`
- `MINIMUM_VALUE`
- `MAXIMUM_VALUE`
- `FIELD_MAPPING_FAILED`
- `TRANSFORMATION_FAILED`

Legacy jobs retain the existing `REQUIRED_FIELD` reason code for backward
compatibility.

### Source-to-target mapping

Input source names are mapped to configured target names before accepted-record
persistence.

Accepted records use target field names. Rejected records preserve their
original source payload.

A source/target collision produces `FIELD_MAPPING_FAILED`.

### Cross-format behaviour

The same immutable schema definition is tested across:

- CSV
- TSV
- JSON
- NDJSON

CSV header checking now uses configured source field names while accepted
records continue using configured target field names.

### Worker integration

The asynchronous worker now:

1. reads the `schema_configuration_version_id` stored on the ingestion job;
2. retrieves that exact immutable version;
3. converts it into the runtime validator configuration;
4. applies it during bounded file processing.

The worker also recognizes `.tsv` as a supported source format.

### Retry and provenance safety

New uploads may select only active schema versions.

An existing job or retry may continue reading the immutable version originally
attached to the job even if that version later becomes inactive. This prevents
a retry from silently switching to a newer active configuration.

## Backward compatibility

Jobs without `schema_configuration_version_id` continue using their stored
legacy `validation_config` or the existing default scientific validation
configuration.

Existing CSV, JSON and NDJSON validation behaviour remains covered by the full
regression suite.

## Test evidence

Local verification completed successfully:

| Check | Result |
| --- | --- |
| Ruff | Passed |
| Focused Week 9 integration suite | 122 passed |
| Full backend regression | 599 passed, 5 skipped |
| Python compilation | Passed |
| Alembic current | `615641db98a8 (head)` |
| Alembic schema-drift check | No new upgrade operations |
| Diff whitespace check | Passed |

The single warning is the existing Starlette `TestClient`/httpx deprecation
warning and is unrelated to this implementation.

## Files added

- `backend/app/services/schema_configuration_validator.py`
- `backend/tests/test_w9_schema_configuration_validator.py`
- `backend/tests/test_w9_schema_configuration_worker.py`
- `backend/tests/test_w9_schema_driven_cross_format.py`

## Files updated

- `backend/app/schemas/validation_config.py`
- `backend/app/services/csv_parser.py`
- `backend/app/services/file_processor.py`
- `backend/app/services/record_validator.py`
- `backend/app/services/schema_configuration_repository.py`
- `backend/app/tasks/ingestion_tasks.py`

## Remaining Week 9 scope outside this task

The following work is not represented as completed by W9-RAV-04:

- automatic runtime audit-event emission and sanitisation verification;
- real-service Docker acceptance using PostgreSQL, Redis, Celery and MinIO;
- independent Week 9 acceptance testing;
- final canonical database ERD/documentation refresh.
