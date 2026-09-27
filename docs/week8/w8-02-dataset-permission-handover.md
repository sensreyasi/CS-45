# W8-02 Dataset Ownership and Permission Persistence

## Owner

Mayur

## Baseline

This work was developed from the W8-01 authorization contract in PR #25.

- Week 8 migration: 74a0d8db132f
- Parent migration: a1352cd1a644

## Implemented scope

W8-02 adds persistent identity-based dataset ownership and explicit
dataset read permissions.

### Dataset ownership

The existing `datasets.owner` column is retained as the persistent
owner-subject field. Its value represents a verified JWT `sub`, not a
bearer token or credential.

Existing datasets with a null or blank owner are migrated to
`legacy-system-owner`. The owner column is now non-null and indexed.

### Explicit permissions

The new `dataset_permissions` table stores:

- Dataset ID
- Permitted subject
- Permission type
- Granting subject
- Creation timestamp

The initial supported permission is `READ`.

A uniqueness constraint on dataset ID, subject and permission prevents
duplicate permission records. Deleting a dataset cascades to its
permission records.

### W8-01 repository contract

`SqlAlchemyDatasetScopeReader` implements:

- `get_dataset_owner_sub(dataset_id)`
- `has_dataset_read_grant(dataset_id, subject)`
- `get_job_dataset_id(job_id)`

Job scope is resolved through ingestion job, file asset and dataset
relationships.

The repository returns scope information only. ADMIN, owner and VIEWER
policy decisions remain the responsibility of W8-03.

### Permission operations

The persistence service provides:

- Idempotent READ permission grants
- Explicit permission queries
- Permission revocation
- Missing-dataset validation
- Job-to-dataset resolution

Raw JWTs, bearer tokens and credentials are not stored.

### Audit identity

The existing non-null `audit_events.actor` field already records the
acting identity. No duplicate audit-subject column was added.

## Compatibility decision

`create_dataset()` now accepts `owner_sub`.

For temporary Week 6 compatibility, callers that do not yet provide an
authenticated subject use `legacy-system-owner`. During W8-03 and W8-08
integration, authenticated upload paths must explicitly pass
`principal.sub`.

## Verification evidence

- Migration upgrade: passed
- Migration downgrade: passed
- Migration re-upgrade: passed
- Focused permission tests: 8 passed
- Related regression tests: 44 passed
- Complete backend suite: 416 passed, 5 skipped
- Ruff: passed
- Python compilation: passed
- Git diff whitespace check: passed

The five skipped tests require their dedicated integration environment.
The remaining Starlette/httpx deprecation warning is existing and
non-blocking.

## Integration handover

### Diksha - W8-03

Use `SqlAlchemyDatasetScopeReader` as the database implementation of
the W8-01 `DatasetScopeReader` protocol.

The authorization policy should allow ADMIN global access, allow owners
and explicitly permitted viewers within their role ceiling, and return
404 for inaccessible datasets and jobs.

### Sreya - API integration

Authenticated dataset creation must pass verified `principal.sub` to
`create_dataset(owner_sub=...)`.

### Ankush - duplicate and storage scope

Duplicate and completed-job lookup must include the resolved dataset
scope. A checksum match in another dataset must not be disclosed or
reused.

### Aditya - runtime privileges

The restricted PostgreSQL application role requires runtime privileges
for `datasets.owner`, `dataset_permissions`, and the
`dataset_permissions_id_seq` sequence.

## Remaining integration work

This branch does not decode JWTs, implement ADMIN/VIEWER policy, wire
authorization into API endpoints, scope duplicate lookup, or constitute
independent real-service acceptance.
