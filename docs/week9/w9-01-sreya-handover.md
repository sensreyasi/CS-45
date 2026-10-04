# W9-SRE-01 Sreya Handover

## What is complete

Sreya froze the Week 9 schema-configuration API and integration boundary.

Delivered:

- database-independent request/response models;
- immutable schema-version response contract;
- reader, writer and sample-validator protocols;
- mock-backable route skeleton for the agreed endpoints;
- CSV, TSV, JSON and NDJSON OpenAPI examples;
- explicit 401/403/404/409/422 behavior;
- backward-compatible upload selection through optional
  `schema_configuration_version_id`;
- isolated contract tests;
- this handover and the detailed contract document.

No final SQLAlchemy repository, Alembic migration, TSV parser or production
route mounting is included.

## Integration responsibility handover

| Owner | Week 9 implementation responsibility | Contract to preserve |
| --- | --- | --- |
| Mayur | Final PostgreSQL schema, Alembic migration, configuration/version repositories, ingestion-job version reference, ERD/database documentation | Implement the reader/writer interfaces; persist immutable versions and creator subject; job stores exact selected version ID |
| Ravi | Schema-driven validation and field mapping, validation-rule execution, sample validation implementation | Preserve field mappings, required/nullable semantics and structured 422 validation behavior |
| Pallavi | TSV detection/reader integration, bounded-batch processing and worker resolution of configuration snapshots | TSV delimiter is a literal tab; worker resolves the exact immutable version selected by the job |
| Diksha | Authorization integration/review for configuration resources and identity-safe errors | Reuse verified `Principal.sub`; mutations ADMIN-only; authenticated reads scoped by access; inaccessible resources return 404 |

## Files added

- `backend/app/schemas/schema_configuration.py`
- `backend/app/services/schema_configuration_contract.py`
- `backend/app/api/schema_configurations_contract.py`
- `backend/tests/test_w9_schema_configuration_contract.py`
- `docs/week9/w9-01-schema-configuration-contract.md`
- `docs/week9/w9-01-sreya-handover.md`

## Integration order

1. Keep this contract PR isolated from final persistence/parser implementation.
2. Mayur adds the final schema/migration and repository adapter.
3. Diksha connects/reviews access rules against the existing Week 8 principal.
4. Ravi connects schema-driven validation and sample validation.
5. Pallavi connects TSV and worker-side immutable version resolution.
6. Add the optional upload field and ingestion-job persistence in the thin
   integration layer after the database contract is available.
7. Run existing CSV/JSON/NDJSON regressions plus TSV and real-service evidence.

## Assumptions frozen

- Supported formats are exactly CSV, TSV, JSON and NDJSON.
- Supported target types initially match the existing validation vocabulary:
  string, integer, float and boolean.
- TSV uses exactly one tab delimiter.
- Duplicate source and target field mappings are rejected.
- Required fields cannot be nullable.
- Configuration versions are immutable.
- Existing uploads may omit `schema_configuration_version_id` during
  transition.
- Inactive/deleted selected versions produce 409 Conflict.
- The worker uses the selected immutable version, never an implicitly newer
  active version.

## Unresolved implementation decisions

These are deliberately left to implementation owners and must not redesign the
contract silently:

- physical PostgreSQL table/index names and surrogate-key strategy;
- exact ownership/sharing table structure for configuration visibility;
- lifecycle mechanism for deactivation/deletion;
- concrete validation-rule catalogue beyond the declaration envelope;
- transformation execution order beyond preserving declaration order;
- whether configuration names are case-sensitive inside a permitted scope.

Any change to an API field, status code, identity rule or version-selection
behavior should be raised in the Week 9 integration discussion before merge.

## Ready-for-review condition

The PR is ready for review when:

- focused contract tests pass;
- the full CI job is green;
- no Week 8 production authorization/database file is modified;
- the branch remains based on stable main;
- the diff remains limited to new Week 9 contract files.
