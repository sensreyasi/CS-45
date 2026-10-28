# W10-SRE-01 Sreya Integration Handover

## Delivered on this branch

Sreya has completed the Week 10 target-profile contract phase:

- target-profile response model;
- immutable target-profile-version model;
- target-field definition model;
- source-to-target mapping representation;
- typed target-record response envelope;
- target-profile and target-record reader protocols;
- production route definitions for profile discovery, versions and typed
  target-record retrieval;
- production router mounting;
- optional `target_profile_version_id` upload form field in OpenAPI;
- safe integration guard so a target-profile selection is never silently
  accepted before persistence is available;
- ADMIN/VIEWER/authentication contract tests;
- inaccessible-resource and safe-unavailable tests;
- OpenAPI route and upload-field tests;
- contract documentation.

## Integration dependencies still required

These are not Sreya-owned database/mapping implementations.

### Client / shared decision

The client-approved target data dictionary must define the actual target fields
and destination structure. This branch deliberately does not invent those
values.

### Mayur - W10-MAY-03

Required before upload selection can become fully operational:

- persistent target-profile tables;
- immutable target-profile-version tables;
- target-field persistence;
- ingestion-job `target_profile_version_id` reference;
- repository adapter implementing `TargetProfileReader`;
- migration and downgrade path.

### Ravi - W10-RAV-02 / W10-RAV-07

Required for typed result production:

- typed-record mapping output;
- transformations and controlled conversions;
- deterministic reason codes;
- approved-field enforcement.

### Pallavi - W10-PAL-04

Pallavi's PR #49 is now merged into `main`.

Available for integration now:

- typed batch-writer contract;
- bounded typed/rejected record staging;
- transactional commit/rollback coordination;
- count reconciliation;
- checkpoint/progress staging;
- `target_profile_version_id` carried through the batch interface;
- large-file baseline evidence.

The final physical PostgreSQL typed-target repository is still dependent on the
Week 10 target schema/database implementation.

### Diksha - W10-DIK-06

Required for final production security acceptance:

- dataset-scoped target-result access;
- target lifecycle/persistence audit actions;
- negative security tests.

## Current integration status

This branch has been updated onto the latest `main` containing Pallavi's
merged PR #49. Sreya's typed target-record response contract is now regression
tested against Pallavi's `TypedBatchRecord` shape, including source record
number, source line and typed values.

## Sreya follow-up after remaining dependencies merge

Once Mayur's repository/migration branch is available:

1. replace the safe-unavailable target-profile dependency with the SQLAlchemy
   repository adapter;
2. validate `target_profile_version_id` during upload;
3. return 404 for unavailable/inaccessible versions;
4. return 409 for inactive profile/version selection;
5. pass and persist the exact selected version on the ingestion job;
6. preserve that version for retries without re-checking current active state;
7. wire the typed target-record reader into the production endpoint;
8. add production-path regression tests;
9. update the OpenAPI/contract evidence and hand off to Yuze.

## Do not change silently

The following contract decisions should be discussed before changing them:

- route names;
- target-profile/version identity fields;
- target-field type vocabulary;
- `target_profile_version_id` upload field name;
- 404 vs 409 selection semantics;
- immutable retry behaviour;
- dataset-scoped target-record access.
