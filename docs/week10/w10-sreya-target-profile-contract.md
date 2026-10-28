# W10-SRE-01 Target Profile and API Contract

## Status

Contract phase implemented by Sreya.

The Week 10 client-approved physical target schema and persistence repository
are not present on the current `main` baseline. This document therefore
freezes the public API and integration interfaces without inventing database
tables or client field names.

## Scope

W10-SRE-01 defines the production contract for:

- target-profile discovery;
- immutable target-profile versions;
- approved target fields;
- source-to-target mapping representation;
- typed target-record retrieval;
- upload selection through `target_profile_version_id`;
- active/inactive selection semantics;
- retry compatibility;
- authentication and safe error behaviour.

The database schema, Alembic migration and typed mapping engine remain owned
by the corresponding Week 10 stories. Pallavi's typed batch-writer service
layer is now merged in PR #49 and this contract is aligned with that interface.

## Target-profile resources

### Target profile

A target profile is the named logical destination for typed data.

Response fields:

- `id`
- `name`
- `description`
- `active_version_id`
- `is_active`
- `created_by`
- `created_at`

### Target profile version

A version is immutable and contains:

- immutable version identity;
- ordered approved target fields;
- source-to-target mapping declarations;
- target data types;
- active/inactive state;
- creator and timestamp metadata.

The API contract does not accept arbitrary table names or column names from an
upload request. Uploads may select only a server-approved profile-version ID.

## Supported target data types

The contract currently supports the Week 10 typed-data vocabulary:

- string
- integer
- big integer
- decimal
- float
- boolean
- date
- timestamp

The physical PostgreSQL representation is owned by the Week 10 database story
and must remain consistent with the client-approved data dictionary.

## Production routes

The following routes are mounted in the FastAPI application:

```text
GET /api/v1/target-profiles
GET /api/v1/target-profiles/{profile_id}
GET /api/v1/target-profiles/{profile_id}/versions
GET /api/v1/ingestions/{job_id}/target-records
```

Repository dependencies are protocol-backed. Until the Week 10 repository
adapter is integrated, the mounted route fails safely with HTTP 503 rather than
returning fabricated data.

## Upload selection contract

The upload contract gains one optional field:

```text
target_profile_version_id: UUID | null
```

Required production behaviour after repository/database integration:

1. Missing selection remains supported during the transition unless the final
   client policy makes the target profile mandatory.
2. A supplied ID must resolve to one accessible immutable profile version.
3. An unavailable or inaccessible version returns HTTP 404.
4. An inactive profile/version returns HTTP 409 for a new upload.
5. The exact selected version ID is persisted on the ingestion job.
6. Retry reuses that stored version and must not re-evaluate current active
   status.
7. The worker must never silently switch an existing job to a newer profile
   version.

The current contract branch deliberately does not silently accept and discard
a target-profile selection before the persistence column/repository exists.

## Typed target-record response

`GET /api/v1/ingestions/{job_id}/target-records` returns a stable envelope
containing:

- job ID;
- source record number;
- optional source line;
- immutable schema-configuration version ID;
- immutable target-profile version ID;
- typed target values;
- persistence timestamp.

The concrete repository must apply the existing dataset-scoped authorization
rules before returning records.

## Security contract

- Authentication is required for all target-profile and target-record routes.
- ADMIN and VIEWER may read profile metadata.
- Typed-result access remains dataset scoped.
- Inaccessible resources return a safe 404.
- Internal repository/database failures must not be exposed to clients.
- The upload request never accepts arbitrary destination table/column names.

Mutation policy and lifecycle audit events are integrated by W10-DIK-06.

## Integration handover

### Mayur

Provide the persistent target-profile/version models, immutable job reference
and repository adapter implementing the target-profile reader contract.

### Ravi

Keep typed output compatible with the `TypedTargetRecord` envelope and the
approved target fields/data types.

### Pallavi

PR #49 is merged. The typed batch-writer contract now carries both
`schema_configuration_version_id` and `target_profile_version_id`, and Sreya's
typed response contract is regression tested against Pallavi's
`TypedBatchRecord` values/source metadata shape. The final PostgreSQL target
repository remains a downstream database integration dependency.

### Diksha

Apply dataset-scoped access to typed results and preserve safe 401/403/404
behaviour.

### Ankush

Include the immutable target-profile version in idempotency/version-integrity
tests where required.

### Yuze

Independently verify lifecycle, selection, retry compatibility and typed-result
retrieval after integration freeze.

## Ready-for-integration checklist

- [x] Target-profile response models defined.
- [x] Target-profile-version model defined.
- [x] Target-field model defined.
- [x] Source-to-target mapping model defined.
- [x] Typed target-record response model defined.
- [x] Reader interfaces defined.
- [x] Production routes mounted.
- [x] ADMIN/VIEWER/authentication contract tests added.
- [x] Inaccessible-resource behaviour covered.
- [x] OpenAPI paths covered by tests.
- [x] Updated onto main after Pallavi PR #49.
- [x] Typed response contract aligned with Pallavi's batch-record interface.
- [ ] Client target data dictionary available.
- [ ] Persistent target-profile repository integrated.
- [ ] Immutable target-profile version stored on ingestion jobs.
- [ ] New-upload 404/409 selection path integrated with the repository.
- [ ] Retry-after-deactivation production regression connected to real
      persistence.
