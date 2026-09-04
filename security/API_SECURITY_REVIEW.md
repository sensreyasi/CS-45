
# API Security Review

## 1. Purpose

This document records the security review and testing performed on the FastAPI backend API for the CS-45 Scientific Data Ingestion Platform.

The review focuses on:

- Input validation
- File upload validation
- Error handling

---

## 2. Components Reviewed

The following files were reviewed:

- `backend/app/main.py`
- `backend/app/api/files.py`
- `backend/app/services/ingestion_service.py`
- `backend/app/schemas/ingestion.py`

The main endpoints reviewed were:

- `GET /health`
- `POST /api/files/upload`

---

## 3. Security Controls Reviewed

### 3.1 Required File Validation

The upload endpoint requires a file:

```python
async def upload_file(file: UploadFile = File(...)):
````

Because the file parameter is required, FastAPI automatically performs request validation when the file is missing.

A missing file request was tested and returned HTTP `422 Unprocessable Entity`.

---

### 3.2 Empty Filename Validation

The API checks whether a filename has been provided:

```python
if not file.filename:
    raise HTTPException(
        status_code=400,
        detail="No file provided"
    )
```

This control was identified during code review.

An empty filename was not tested as a separate test case during this review.

---

### 3.3 File Extension Validation

The API checks whether the uploaded filename ends with `.csv`:

```python
if not file.filename.lower().endswith(".csv"):
    raise HTTPException(
        status_code=400,
        detail="Only CSV files are allowed"
    )
```

This control was tested using a `.txt` file and correctly rejected the file.

However, extension validation alone does not confirm that the actual file content is valid CSV.

---

# 4. API Security Test Cases

The following test cases were performed against the running FastAPI application.

---

## Test Case 1 — Health Check Endpoint

### Objective

Verify that the health endpoint is available and returns the expected response without exposing sensitive information.

### Request

```http
GET /health
```

### Expected Result

The endpoint should return:

* HTTP `200 OK`
* A simple health status
* No sensitive application information

### Actual Result

```text
HTTP 200 OK
```

Response:

```json
{
  "status": "healthy"
}
```

### Security Assessment

**PASS**

The endpoint returned the expected health status.

No sensitive information was observed in the response body.

---

## Test Case 2 — Valid CSV File Upload

### Objective

Verify that a valid CSV file can be uploaded successfully.

### Request

```http
POST /api/files/upload
```

File uploaded:

```text
hello.csv
```

The request was sent as a multipart/form-data upload.

### Expected Result

The API should:

* Accept the CSV file
* Return HTTP `200 OK`
* Generate a job ID
* Return the filename
* Return the upload status
* Return the expected response structure

### Actual Result

```text
HTTP 200 OK
```

Example response:

```json
{
  "job_id": "853d5b4d-8fdf-4fef-8248-0ec0931f9fe4",
  "filename": "hello.csv",
  "status": "received",
  "total_records": 0,
  "accepted_records": 0,
  "rejected_records": 0
}
```

### Security Assessment

**PASS**

The API successfully accepted the `.csv` file and returned the expected response structure.

The response included a UUID-style job ID and did not expose sensitive information.

---

## Test Case 3 — Non-CSV File Upload

### Objective

Verify that the API rejects files with an unsupported file extension.

### Request

```http
POST /api/files/upload
```

File uploaded:

```text
hello.txt
```

### Expected Result

The API should reject the file because it does not have a `.csv` extension.

Expected status:

```text
400 Bad Request
```

### Actual Result

```text
HTTP 400 Bad Request
```

Response:

```json
{
  "detail": "Only CSV files are allowed"
}
```

### Security Assessment

**PASS**

The API correctly rejected the `.txt` file.

This confirms that the current filename extension validation is working.

---

## Test Case 4 — Invalid Content with CSV Extension

### Objective

Verify whether the API checks the actual contents of an uploaded file rather than relying only on the filename extension.

### Request

```http
POST /api/files/upload
```

A file with invalid/non-CSV content was given a `.csv` extension.

File used:

```text
fake.csv
```

### Expected Result

The API should verify that the uploaded file actually contains valid CSV content.

If the file is not valid CSV, it should be rejected.

### Actual Result

```text
HTTP 200 OK
```

The API accepted the file and returned a normal upload response.

### Security Assessment

**FAIL — SECURITY FINDING**

The API currently checks the filename extension but does not validate the actual file content at this stage.

Therefore, a file containing invalid or non-CSV data can potentially pass the current extension check simply by being named with a `.csv` extension.

---

## Test Case 5 — Missing File

### Objective

Verify that the API correctly handles an upload request where the required file is not provided.

### Request

```http
POST /api/files/upload
```

No file was supplied.

### Expected Result

The API should reject the request because the `file` parameter is required.

Expected status:

```text
422 Unprocessable Entity
```

### Actual Result

```text
HTTP 422 Unprocessable Entity
```

FastAPI returned a validation error because the required file parameter was missing.

### Security Assessment

**PASS**

FastAPI correctly prevented the request from being processed without the required file parameter.

No application stack trace was observed.

---

## Test Case 6 — Undefined Endpoint

### Objective

Verify that requests to undefined API endpoints return a controlled error response without exposing sensitive internal information.

### Request

```http
GET /does-not-exist
```

### Expected Result

The API should return:

* HTTP `404 Not Found`
* A generic error message
* No Python stack trace
* No filesystem paths
* No database information
* No environment variables or secrets
* No other sensitive internal information

### Actual Result

```text
HTTP 404 Not Found
```

Response:

```json
{
  "detail": "Not Found"
}
```

The HTTP response also included:

```text
Server: uvicorn
```

### Security Assessment

**PASS**

The undefined endpoint returned a generic `404 Not Found` response.

Testing did not reveal:

* Python stack traces
* Filesystem paths
* Database details
* Environment variables
* Other sensitive internal information

The `Server: uvicorn` header identifies the web server software. This does not expose sensitive application information by itself, but it may be considered for hardening in a production deployment.

---

# 5. API Security Findings

## API-01 — Insufficient File Content Validation

### Description

The upload endpoint currently validates the filename extension but does not verify that the actual uploaded content is valid CSV.

### Evidence

The test file `fake.csv` contained invalid/non-CSV content but was accepted by the API with:

```text
HTTP 200 OK
```

### Security Impact

An attacker or user could upload content that is not actually valid CSV data by simply giving the file a `.csv` extension.

If the file is processed by later ingestion or database components, malformed or unexpected data could potentially reach those components.

### Recommendation

Implement content-level CSV validation before accepting the file for further processing.

Recommended controls include:

* Parse the uploaded file as CSV.
* Validate the expected CSV structure.
* Validate required headers/columns.
* Reject malformed CSV data.
* Apply a maximum file size limit.
* Validate individual rows and fields before database ingestion.

### Status

**Open**

---

## API-02 — Error Handling and Information Disclosure

### Description

Undefined routes return HTTP `404 Not Found` with a generic JSON error message.

### Testing Result

Testing did not reveal:

* Python stack traces
* Filesystem paths
* Database details
* Environment variables
* Other sensitive internal information

The response was:

```json
{
  "detail": "Not Found"
}
```

The response also exposed the web server through:

```text
Server: uvicorn
```

This is a minor information-disclosure/hardening observation rather than a confirmed vulnerability.

### Security Assessment

**PASS**

The API's tested error response did not expose sensitive internal application information.

### Recommendation

For production deployment, consider reducing unnecessary server/version information in HTTP response headers where practical.

### Status

**Passed — Minor Hardening Observation**

---

# 6. Positive Security Controls Observed

The following positive security controls were identified during the review:

* The upload endpoint requires a file parameter.
* Missing file requests are rejected with HTTP `422`.
* Empty filenames are explicitly checked.
* Non-CSV file extensions are rejected.
* Invalid file extensions return controlled HTTP errors.
* The upload endpoint uses a Pydantic response model.
* Job IDs are generated using UUID4.
* Undefined endpoints return a generic `404 Not Found` response.
* No Python stack traces were observed during the tested error cases.
* No sensitive information was observed in the tested `404` response.

---

# 7. Recommended Security Improvements

### 7.1 Validate Actual CSV Content

Do not rely only on the `.csv` filename extension.

The application should parse and validate the uploaded file content.

### 7.2 Validate CSV Structure

Validate:

* Required headers
* Expected columns
* Data types
* Malformed rows
* Unexpected fields

### 7.3 Implement File Size Limits

Set a maximum upload size to reduce the risk of resource exhaustion from very large files.

### 7.4 Implement Secure Filename Handling

Filename values should be treated as untrusted input.

If filenames are later used for filesystem storage, they should be sanitised or replaced with generated server-side filenames.

### 7.5 Maintain Safe Error Responses

Application errors should return controlled messages and should not expose:

* Stack traces
* Internal filesystem paths
* Database connection details
* Environment variables
* Secrets
* Internal implementation details

### 7.6 Consider Production Server Header Hardening

The `Server: uvicorn` response header was observed during testing.

This is not currently considered a security vulnerability, but unnecessary server information could be reduced as part of production hardening.

### 7.7 Add Authentication and Authorisation

The current API review did not identify authentication or role-based access control on the reviewed endpoints.

Future implementation should ensure that protected API operations require appropriate authentication and authorisation.

---

# 8. Test Case Summary

| Test Case | Test                                  |      Expected | Actual | Status |
| --------- | ------------------------------------- | ------------: | -----: | ------ |
| TC-01     | Health check                          |           200 |    200 | PASS   |
| TC-02     | Valid `hello.csv` upload              |           200 |    200 | PASS   |
| TC-03     | `hello.txt` upload                    |           400 |    400 | PASS   |
| TC-04     | Invalid content with `.csv` extension | File rejected |    200 | FAIL   |
| TC-05     | Missing file                          |           422 |    422 | PASS   |
| TC-06     | Undefined endpoint                    |           404 |    404 | PASS   |

### Test Result

**5 of 6 test cases passed.**

The only failed test was **TC-04**, which identified the confirmed security finding **API-01 — Insufficient File Content Validation**.

---

# 9. Overall API Security Assessment

The current FastAPI implementation provides basic input validation and controlled HTTP responses.

The review confirmed that:

* Required file validation is working.
* Unsupported file extensions are rejected.
* Missing file requests are handled by FastAPI validation.
* The response structure is controlled through a Pydantic response model.
* Undefined routes return generic error responses.
* No sensitive information or stack traces were observed in the tested error responses.

The main confirmed security issue is that the API currently relies on the filename extension to identify CSV files and does not validate the actual file content.

Additional security controls should be added as the ingestion pipeline is developed, particularly:

* CSV content validation
* File size limits
* Secure filename handling
* Authentication
* Authorisation/RBAC
* Production error handling and server hardening

---

# 10. Conclusion

The API security review identified several positive security controls in the current FastAPI implementation.

The most significant finding is **API-01 — Insufficient File Content Validation**, demonstrated by the successful upload of invalid content using a `.csv` filename.

The error-handling test for an undefined endpoint passed successfully. The API returned a generic `404 Not Found` response without exposing stack traces, filesystem paths, database details, environment variables, or other sensitive internal information.

The `Server: uvicorn` header was observed as a minor production-hardening consideration rather than a confirmed vulnerability.

Further security testing should be performed as database integration, file processing, authentication, and authorisation functionality are added to the platform.

```
```
