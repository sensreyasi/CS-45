# File Upload Security

## Purpose

The file-upload security layer protects the CS-45 ingestion pipeline before
uploaded content is stored and queued for asynchronous processing.

The Week 8 upload endpoint is:

`POST /api/files/upload`

It currently supports CSV, JSON and NDJSON. TSV is not yet accepted by this
Week 8 endpoint; TSV support is part of the later schema-driven ingestion work.

## Supported extensions and MIME types

| Extension | Accepted MIME/content types |
|---|---|
| `.csv` | `text/csv`, `application/csv`, `application/vnd.ms-excel`, `text/plain` |
| `.json` | `application/json`, `text/json`, `text/plain` |
| `.ndjson` | `application/x-ndjson`, `application/ndjson`, `application/json`, `text/plain`, and the guarded fallback `application/octet-stream` |

The generic `application/octet-stream` MIME type is **not** accepted
globally. It is allowed only when the uploaded filename identifies an
`.ndjson` file. CSV, JSON and unsupported extensions continue to reject this
generic MIME type.

`.jsonl` is not an accepted alias in the current upload contract.

## NDJSON octet-stream fallback

Some clients and browsers send a valid `.ndjson` file as
`application/octet-stream`. For this one fallback case the upload layer:

1. Requires the `.ndjson` extension.
2. Retains the configured upload-size limit.
3. Rejects binary/NUL content and invalid UTF-8.
4. Reads the upload in bounded chunks rather than loading the whole file.
5. Validates each non-empty NDJSON line as JSON.
6. Requires each fallback record to be a JSON object, matching the NDJSON
   reader contract.
7. Enforces the per-record size limit.
8. Rejects malformed or empty fallback content before it is stored or queued.
9. Resets the upload stream before the normal secure-storage path continues.

A valid fallback upload then follows the existing asynchronous workflow:
secure raw storage, checksum/size verification, ingestion-job creation, Celery
dispatch and the existing NDJSON reader/validation/persistence path.

## Other security controls

### Extension validation

Only these Week 8 extensions are accepted:

- `.csv`
- `.json`
- `.ndjson`

Unsupported extensions such as `.exe`, `.zip`, `.tsv` and `.jsonl`
are rejected by the current endpoint.

### Filename handling

User-provided filenames are metadata only. Storage uses a server-generated
key, and filename/path traversal input does not control the storage location.

### Upload and record-size limits

The default maximum upload size is 10 MB and remains configurable through
`MAX_UPLOAD_SIZE_MB`.

The per-record limit remains configurable through
`MAX_RECORD_SIZE_BYTES`.

### Text and binary checks

The upload layer rejects:

- empty uploads;
- NUL/binary content;
- invalid UTF-8;
- unsupported extension/MIME combinations;
- malformed NDJSON when the octet-stream fallback is used.

Normal CSV, JSON and NDJSON processing continues through the existing format
readers and validation pipeline.

### SHA-256 integrity

Accepted uploads are hashed with SHA-256. After storage, the API verifies that
the stored size and checksum match the values calculated during validation
before creating the ingestion job.

## Rejection conditions

| Code | Condition |
|---|---|
| `UPLOAD-001` | Missing filename |
| `UPLOAD-002` | Unsupported file extension |
| `UPLOAD-003` | Unsupported or mismatched MIME/content type |
| `UPLOAD-004` | Empty file |
| `UPLOAD-005` | File exceeds configured upload-size limit |
| `UPLOAD-006` | Binary/NUL content detected |
| `UPLOAD-007` | Invalid UTF-8 |
| `UPLOAD-008` | Missing/invalid CSV header |
| `UPLOAD-009` | Malformed CSV |
| `UPLOAD-010` | Record exceeds configured record-size limit |
| `UPLOAD-011` | Malformed/unsupported JSON document |
| `UPLOAD-012` | Invalid NDJSON record |

API errors are passed through the existing safe-message handling so internal
paths, stack traces and sensitive configuration are not exposed.

## HTTP behavior

Security-related responses include:

- `202 Accepted` — a new valid upload is queued.
- `200 OK` — an identical reusable ingestion already exists.
- `400 Bad Request` — invalid extension, empty/binary/UTF-8 content, or
  malformed guarded NDJSON fallback.
- `413 Payload Too Large` — configured upload-size limit exceeded.
- `415 Unsupported Media Type` — unsupported or mismatched MIME type.
- `401 Unauthorized` / `403 Forbidden` — existing authentication and role
  rules continue to apply.

## Regression coverage

Automated coverage includes:

- normal CSV upload;
- normal JSON upload;
- normal NDJSON upload;
- valid `.ndjson` + `application/octet-stream` acceptance;
- malformed and non-object NDJSON fallback rejection;
- unsupported-extension octet-stream rejection;
- octet-stream rejection for CSV;
- bounded/chunked validation;
- upload-size and per-record-size enforcement;
- authentication and authorization;
- end-to-end NDJSON worker processing and PostgreSQL persistence.

The octet-stream rule is deliberately narrow and does not make generic binary
uploads valid.
