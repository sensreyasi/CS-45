# W9-ANK-05 Configuration Integrity Rules

## Raw checksum

The SHA-256 checksum remains based only on the raw file bytes.

Schema configuration IDs or versions must not be included in the raw-file checksum.

## Duplicate and job reuse

An existing ingestion job may only be reused when these values are compatible:

- authenticated owner;
- authorised dataset scope;
- raw-file checksum;
- schema configuration version;
- reusable job status.

### Same file and same configuration version

The existing compatible job may be reused.

### Same file and different configuration version

A new ingestion job and separate result set must be created.

The previous processed result must not be reused.

### Changed file and same configuration version

Changed file content produces a new SHA-256 checksum and should be processed as a new file/version.

## Cross-user isolation

Jobs belonging to another user must never be disclosed or reused, even when the checksum and schema configuration version are identical.

## Raw-object reuse

Identical raw file bytes may reuse the same raw-storage object where safe.

Raw-object reuse must not automatically mean processing-job reuse.

## Result isolation

Accepted and rejected results created with different schema configuration versions must remain separate and must not overwrite each other.

## Retry behaviour

A retry must use the schema configuration version originally attached to the ingestion job.

A retry must not automatically use a newer active configuration version or create an unnecessary new job.

## Expected behaviour

| Scenario | Expected result |
| --- | --- |
| Same file + same configuration version | Reuse compatible existing job |
| Same file + different configuration version | New job and result set |
| Changed file + same configuration | New checksum/version/job |
| Same file + different user | Separate identity-scoped job |
| Retry failed job | Original job and original configuration version |
| Same raw bytes + different configurations | Raw object may be reused, results remain separate |# W9-ANK-05 — Configuration Version Integrity and Storage Compatibility

## Purpose

This document defines the duplicate, versioning, storage and retry behaviour required when schema configuration versions are introduced into the ingestion workflow.

## 1. Raw File Checksum

The SHA-256 checksum continues to represent only the raw file bytes.

The schema configuration ID or version must not be included in the raw file checksum.

Therefore, identical raw files continue to have the same checksum even when they are processed using different schema configuration versions.

## 2. Job Reuse Rules

An existing ingestion job may only be reused when all required identity conditions are compatible:

- authenticated owner/user;
- authorised dataset scope;
- raw file checksum;
- schema configuration version;
- reusable job status.

### Same File + Same Configuration Version

If the same authorised user uploads the same file to the same dataset scope using the same schema configuration version, the existing compatible job may be reused according to the current duplicate-job contract.

### Same File + Different Configuration Version

If the raw file is identical but a different schema configuration version is selected, the previous processed result must not be reused.

A separate ingestion job and result set must be created.

The raw object may still be reused where storage rules safely permit this.

### Changed File + Same Configuration Version

If the file content changes, the SHA-256 checksum changes.

The upload must therefore be treated as a new file/version and processed as a new ingestion job according to the existing dataset-version rules.

## 3. Cross-User Isolation

Duplicate detection must remain scoped to the verified authenticated owner and authorised dataset scope.

A job belonging to another user must never be disclosed or reused even when the raw file checksum and configuration version are identical.

## 4. Raw Object Reuse

Raw storage identity remains based on the original file bytes.

Where permitted by the storage implementation, identical raw data may reuse an existing raw object.

Reusing a raw object must not imply reuse of the processing job or processed results.

For example:

- Same raw file + configuration version A = processing result A.
- Same raw file + configuration version B = separate processing result B.
- The underlying identical raw object may be safely reused if scope and storage rules allow it.

## 5. Result Object Isolation

Accepted and rejected output objects generated using different schema configuration versions must not overwrite each other.

Result locations or object keys must provide sufficient processing identity so that separate configuration versions produce independent output sets.

## 6. Retry Behaviour

A retry must use the schema configuration version originally attached to the ingestion job.

A retry must not automatically select a newer configuration version that later becomes active.

Retrying an existing job must not create an unnecessary new ingestion job.

Existing accepted/rejected cleanup and idempotency behaviour must remain intact.

## 7. Expected Behaviour Matrix

| Scenario | Expected Result |
| --- | --- |
| Same file + same configuration version + same authorised scope | Existing compatible job may be reused |
| Same file + different configuration version | New processing job/result set |
| Changed file + same configuration version | New checksum/file version and processing job |
| Same file + same configuration version + different user | Separate identity-scoped job |
| Failed job retry | Original job and original configuration version reused |
| Same raw bytes processed using different configurations | Raw object may be reused safely, but processing results remain separate |

## 8. Integrity Requirements

The implementation must preserve:

- raw-file checksum integrity;
- owner and dataset-scope isolation;
- configuration-version isolation;
- duplicate-job safety;
- retry determinism;
- result-object isolation;
- orphan-object cleanup;
- existing CSV, JSON and NDJSON behaviour.

These rules form the basis for W9-ANK-05.2 through W9-ANK-05.6.
