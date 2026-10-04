# W9-MAY-02 Final Database Schema and Persistence Handover

## Outcome

Week 9 adds durable PostgreSQL persistence for reusable schema
configurations and immutable schema versions.

The implementation preserves all existing dataset, file, ingestion,
checkpoint, rejection, audit and provenance structures. Existing uploads
remain compatible because selecting a schema version is optional.

## Migration

Week 9 migration:

```text
615641db98a8_add_week_9_schema_configuration_.py
```

Parent revision:

```text
74a0d8db132f
```

The migration was verified through:

- Upgrade from the populated Week 8 database
- Downgrade to `74a0d8db132f`
- Re-upgrade to `615641db98a8`
- `alembic check`
- Existing database regression tests
- Week 9 repository and ingestion-version tests

## Entity relationships

```mermaid
erDiagram
    SCHEMA_CONFIGURATIONS ||--|{ SCHEMA_CONFIGURATION_VERSIONS : contains
    SCHEMA_CONFIGURATIONS o|--o| SCHEMA_CONFIGURATION_VERSIONS : selects_active
    SCHEMA_CONFIGURATION_VERSIONS ||--|{ SCHEMA_FIELDS : defines
    SCHEMA_CONFIGURATION_VERSIONS o|--o{ INGESTION_JOBS : selected_by

    SCHEMA_CONFIGURATIONS {
        uuid id PK
        string name
        text description
        string created_by
        boolean is_active
        uuid active_version_id FK
        timestamp created_at
    }

    SCHEMA_CONFIGURATION_VERSIONS {
        uuid id PK
        uuid configuration_id FK
        integer version_number
        text description
        string format
        string delimiter
        boolean has_header
        string encoding
        jsonb validation_rules
        jsonb transformations
        boolean is_active
        string created_by
        timestamp created_at
    }

    SCHEMA_FIELDS {
        integer id PK
        uuid configuration_version_id FK
        integer position
        string source_name
        string target_name
        string data_type
        boolean required
        boolean nullable
    }

    INGESTION_JOBS {
        uuid job_id PK
        integer file_id FK
        uuid schema_configuration_version_id FK
        string status
        jsonb validation_config
    }
```

## Data dictionary

### `schema_configurations`

| Column | Type | Null | Purpose |
|---|---|---:|---|
| `id` | UUID | No | Stable configuration identifier |
| `name` | VARCHAR(255) | No | Human-readable configuration name |
| `description` | TEXT | Yes | Optional configuration description |
| `created_by` | VARCHAR(255) | No | Authenticated creator subject |
| `is_active` | BOOLEAN | No | Configuration lifecycle status |
| `active_version_id` | UUID | Yes | Current default version |
| `created_at` | TIMESTAMPTZ | No | Creation timestamp |

The combination of `created_by` and `name` is unique.

### `schema_configuration_versions`

| Column | Type | Null | Purpose |
|---|---|---:|---|
| `id` | UUID | No | Stable immutable version identifier |
| `configuration_id` | UUID | No | Parent configuration |
| `version_number` | INTEGER | No | Ordered version beginning at one |
| `description` | TEXT | Yes | Version-specific description |
| `format` | VARCHAR(16) | No | CSV, TSV, JSON or NDJSON |
| `delimiter` | VARCHAR(1) | Yes | CSV delimiter or literal TSV tab |
| `has_header` | BOOLEAN | No | Header-row behaviour |
| `encoding` | VARCHAR(50) | No | Source text encoding |
| `validation_rules` | JSONB | No | Ordered validation declarations |
| `transformations` | JSONB | No | Ordered transformation declarations |
| `is_active` | BOOLEAN | No | Whether jobs may select the version |
| `created_by` | VARCHAR(255) | No | Version creator subject |
| `created_at` | TIMESTAMPTZ | No | Version creation timestamp |

The combination of `configuration_id` and `version_number` is unique.
Creating a new version inserts a new row. Existing version definitions are
not updated by the repository.

### `schema_fields`

| Column | Type | Null | Purpose |
|---|---|---:|---|
| `id` | INTEGER | No | Surrogate field identifier |
| `configuration_version_id` | UUID | No | Owning immutable version |
| `position` | INTEGER | No | Stable declaration order |
| `source_name` | VARCHAR(255) | No | Input field name |
| `target_name` | VARCHAR(255) | No | Normalised output field name |
| `data_type` | VARCHAR(32) | No | string, integer, float or boolean |
| `required` | BOOLEAN | No | Whether the field must exist |
| `nullable` | BOOLEAN | No | Whether null values are accepted |

Within one version, position, source name and target name are individually
unique. A required field cannot be nullable.

### `ingestion_jobs` addition

| Column | Type | Null | Purpose |
|---|---|---:|---|
| `schema_configuration_version_id` | UUID | Yes | Exact version selected for the job |

The column is nullable for backward compatibility. The foreign key uses
`ON DELETE RESTRICT`. A version referenced by a job cannot be deleted,
preserving historical provenance.

## Format constraints

PostgreSQL enforces these format rules:

- Supported formats are CSV, TSV, JSON and NDJSON.
- TSV requires a literal tab delimiter.
- CSV accepts a single-character delimiter or `NULL`.
- JSON and NDJSON require a `NULL` delimiter.
- Version numbers and field positions begin at one.
- Supported field types are string, integer, float and boolean.
- Required fields cannot also be nullable.

Pydantic validates the same rules before persistence.

## Repository behaviour

`SqlAlchemySchemaConfigurationRepository` implements Sreya's Week 9 reader
and writer contracts. It provides:

- Creation of a configuration and version one atomically
- Creation of later immutable versions
- Active-version pointer updates
- Exact immutable-version lookup
- Ordered field reconstruction
- Validation-rule and transformation reconstruction
- Duplicate-name conflict handling
- Inactive-version conflict handling
- Automatic rollback after failed writes

## Visibility decision

For the Week 9 prototype, active schema configurations form a shared
authenticated catalogue.

- ADMIN and VIEWER identities may read active configurations.
- Mutation remains ADMIN-only at the API authorization layer.
- `created_by` records ownership and audit provenance.
- A future release may add per-configuration sharing records if required.

## Ingestion compatibility

Existing callers may omit `schema_configuration_version_id`. Their jobs store
`NULL` and continue using the existing `validation_config` behaviour.

When a version is supplied:

1. The identifier is validated as a UUID.
2. The exact version must exist.
3. The version must be active.
4. The identifier is stored on the ingestion job.
5. Retry and worker processing must reuse that exact identifier.

The worker must never silently replace it with a newer active version.

## Test evidence

The complete backend quality gate passed:

```text
552 passed, 5 skipped, 1 warning
```

The Starlette TestClient deprecation warning is pre-existing and unrelated to
the Week 9 database implementation.

Focused Week 9 database tests cover:

- Configuration and initial-version creation
- CSV and TSV version persistence
- Ordered field reconstruction
- Validation-rule and transformation persistence
- Shared authenticated read access
- Duplicate-name conflict handling
- New-version creation and preservation of older snapshots
- Inactive-version rejection
- Legacy jobs without a version
- Exact job-to-version persistence
- Missing-version rejection
- Prevention of deletion while referenced by a job
- Existing database-service regression

## Integration handover

- Sreya: use the repository adapter for schema-configuration API dependencies.
- Diksha: review ADMIN mutation and authenticated shared-read policy.
- Ravi: consume reconstructed fields, validation rules and transformations.
- Pallavi: resolve the exact job version before processing any supported format.
- Yuze: include migration, repository, access and retry scenarios in acceptance.
- Aditya: retain migration-before-runtime-role ordering in Compose and CI.

## Remaining integration boundaries

This database contribution does not claim completion of:

- Production router mounting
- Sample-validation execution
- Worker-side schema resolution
- UI schema selection
- Per-configuration permission sharing
- Full Week 9 end-to-end acceptance

These are integration responsibilities owned by the relevant Week 9 tasks.
