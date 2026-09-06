# API Security Review

> Initial Week 4 findings were reviewed on 6 September 2026 against
> `integration/mvp`.

## 1. Purpose

This document records the current security review of the FastAPI API for the
CS-45 Scientific Data Ingestion Platform.

The review covers:

* API input validation
* CSV upload security
* Filename handling
* Upload-size enforcement
* Error responses
* Authentication and authorisation
* Production security limitations

## 2. Scope

The following endpoints were reviewed:

| Endpoint            | Method | Purpose                  |
| ------------------- | ------ | ------------------------ |
| `/health`           | GET    | Application health check |
| `/api/files/upload` | POST   | Secure CSV ingestion     |

The following implementation areas support these endpoints:

* `backend/app/api/files.py`
* `backend/app/services/file_security.py`
* `backend/app/services/csv_parser.py`
* `backend/app/services/record_validator.py`
* `backend/app/services/ingestion_service.py`

## 3. Implemented Security Controls

### 3.1 Required Upload

The upload endpoint requires a multipart file parameter. Requests without the
required file are rejected by FastAPI request validation.

**Result: IMPLEMENTED**

### 3.2 File Type Validation

The upload process restricts uploads to CSV files and validates both the
filename extension and submitted content type.

Unsupported extensions and content types receive controlled client-error
responses.

**Result: IMPLEMENTED AND VERIFIED**

### 3.3 File Content Validation

The application does not rely only on the `.csv` extension. Upload validation
checks for:

* Empty content
* Binary content
* Invalid UTF-8 content
* Missing or malformed CSV headers
* Missing required columns

A binary file renamed with a `.csv` extension is rejected.

**Result: IMPLEMENTED AND VERIFIED**

This resolves the original Week 4 finding concerning insufficient file-content
validation.

### 3.4 Upload Size Limit

The current MVP rejects files larger than 10 MiB with HTTP 413.

The limit is fixed for the local MVP. External configuration of the limit is
deferred to a future deployment phase.

**Result: IMPLEMENTED AND VERIFIED**

### 3.5 Safe Filename Handling

User-provided filenames are treated as untrusted input. Stored filenames are
sanitised and prefixed with a randomized identifier rather than using the
original filename directly as a filesystem path.

**Result: IMPLEMENTED AND VERIFIED**

### 3.6 Record Validation

CSV records are validated on the backend. Invalid records are separated from
accepted records and stored with explainable rejection reasons.

Accepted and rejected counts must equal the total record count.

**Result: IMPLEMENTED AND VERIFIED**

### 3.7 Integrity Metadata

The ingestion process calculates a SHA-256 checksum and stores it with the file
metadata.

**Result: IMPLEMENTED AND VERIFIED**

## 4. HTTP Response Behaviour

| Condition                                  | Response                        |
| ------------------------------------------ | ------------------------------- |
| Valid CSV upload                           | HTTP 200 with ingestion summary |
| Invalid filename, extension or CSV content | HTTP 400                        |
| File larger than 10 MiB                    | HTTP 413                        |
| Unsupported content type                   | HTTP 415                        |
| Missing multipart file                     | HTTP 422                        |
| Undefined endpoint                         | HTTP 404                        |

The upload response includes the ingestion job identifier, completion status
and total, accepted and rejected record counts.

Expected validation failures return controlled responses. No stack traces,
database credentials or connection strings were observed in the tested client
responses.

Unexpected application and infrastructure failures require further review
before production deployment.

## 5. Findings Status

| ID     | Finding                                                  | Status                    | Priority |
| ------ | -------------------------------------------------------- | ------------------------- | -------- |
| API-01 | File content could be disguised using a `.csv` extension | RESOLVED                  | High     |
| API-02 | Upload resource exhaustion                               | MITIGATED BY 10 MiB LIMIT | High     |
| API-03 | Unsafe user-provided filenames                           | RESOLVED FOR MVP          | High     |
| API-04 | Upload endpoint does not require authentication          | OPEN - DEFERRED           | High     |
| API-05 | API does not implement rate limiting                     | BACKLOG                   | Medium   |
| API-06 | Production TLS, reverse-proxy and header hardening       | PLANNED                   | Medium   |
| API-07 | Unexpected-error sanitisation requires production review | NEEDS REVIEW              | Medium   |

## 6. Verification Evidence

Verification performed on 6 September 2026 confirmed:

* The complete automated test suite passes 59 tests.
* The API-specific test suite passes 10 tests.
* The FastAPI and PostgreSQL containers become healthy.
* `GET /health` returns HTTP 200.
* OpenAPI documents HTTP 400, 413 and 415 upload responses.
* Mixed CSV ingestion reports 8 total records, 4 accepted and 4 rejected.
* The ingestion job and record counts are persisted in PostgreSQL.
* Stored file metadata includes a randomized safe filename and SHA-256
  checksum.
* FastAPI and PostgreSQL host ports are restricted to `127.0.0.1`.

## 7. Remaining Security Work

The following controls are not implemented in the current MVP:

* Authentication
* Backend-enforced role-based access control
* Rate limiting
* User-attributed audit logging
* TLS and reverse-proxy hardening
* Production security headers
* Deployment secret management
* Security monitoring and alerting
* Consistent sanitisation of unexpected internal errors

The localhost network binding reduces exposure during local development but
does not replace authentication or authorisation.

## 8. Overall Assessment

The API implements the file-upload and validation controls required for an
isolated local MVP demonstration. The original disguised-file, unsafe-filename
and oversized-upload risks have been addressed and covered by automated tests.

The API remains unauthenticated and must not be exposed publicly. Before shared
or production deployment, authentication, backend authorisation, rate limiting,
TLS, production network controls, restricted database privileges and security
monitoring must be implemented and verified.
