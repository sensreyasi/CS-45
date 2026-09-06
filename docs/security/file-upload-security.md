# File Upload Security

## Purpose

The File Upload Security component protects the CS-45 scientific data ingestion pipeline before uploaded files are passed to the ingestion service.

Security validation runs before CSV processing.

## Security Controls

### 1. File Extension Validation

Only CSV files are allowed during the current development sprint.

Allowed:

- `.csv`
- `.CSV`

Rejected examples:

- `.exe`
- `.py`
- `.zip`
- `.txt`

### 2. MIME / Content-Type Validation

The application checks the uploaded file content type in addition to the filename.

Accepted development content types include:

- `text/csv`
- `application/csv`
- `application/vnd.ms-excel`
- `text/plain`

The application does not rely only on the filename.

### 3. Filename Sanitisation

User-provided filenames are sanitised before server-side use.

Unsafe path information is removed and a UUID-based filename is generated.

Example:

Input:

`../../../etc/passwd.csv`

Safe server-side filename:

`<uuid>_passwd.csv`

This helps protect against path traversal attacks.


### 4. Configurable Upload Size

The maximum upload size is configurable using the environment variable:

`MAX_UPLOAD_SIZE_MB`

The default development limit is 10 MB.

Example for a 1 GB upload limit:

`MAX_UPLOAD_SIZE_MB=1024`

Larger limits can also be configured depending on the deployment environment and available resources.

### 5. Empty and Malformed File Detection

The security layer rejects:

- Empty files
- Binary files renamed as CSV
- Invalid UTF-8 content
- CSV files without a valid header
- Malformed CSV content

### 6. SHA-256 Integrity Checksum

A SHA-256 checksum is generated for accepted uploads.

This can support:

- File integrity verification
- Provenance
- Audit records
- Dataset version tracking

## Rejection Conditions

| Code | Condition | Result |
|---|---|---|
| UPLOAD-001 | Missing filename | Reject |
| UPLOAD-002 | Unsupported file extension | Reject |
| UPLOAD-003 | Unsupported MIME/content type | Reject |
| UPLOAD-004 | Empty file | Reject |
| UPLOAD-005 | File exceeds configured size limit | Reject |
| UPLOAD-006 | Binary content detected | Reject |
| UPLOAD-007 | Invalid UTF-8 encoding | Reject |
| UPLOAD-008 | Missing or invalid CSV header | Reject |
| UPLOAD-009 | Malformed CSV | Reject |

## HTTP Responses

The upload endpoint is:

`POST /api/files/upload`

Current security-related responses include:

- `400 Bad Request` - invalid extension or malformed upload
- `413 Payload Too Large` - file exceeds upload limit
- `415 Unsupported Media Type` - unsupported MIME/content type

## Security Processing Flow

User Upload

↓

FastAPI Upload Endpoint

↓

File Upload Security Validation

↓

Safe File

↓

Ingestion Service

↓

Parser / Validation / Database

Unsafe uploads are rejected before reaching the ingestion service.

## Testing

Security tests cover:

- Valid CSV extension
- Uppercase CSV extension
- EXE rejection
- Python file rejection
- ZIP rejection
- Missing filename
- MIME/content-type validation
- Path traversal protection
- Windows path traversal protection
- File-size restriction
- Empty-file rejection
- Binary-file rejection
- Invalid UTF-8 rejection
- CSV structure validation
- Invalid header rejection
- SHA-256 checksum verification

Current complete backend test result:

`27 passed`
