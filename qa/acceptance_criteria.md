# Acceptance Criteria

## Purpose

These acceptance criteria define the expected behaviour of the CSV ingestion and validation process.

---

## AC-001 - Valid CSV

### Given
A CSV file contains all required columns:

- variant_id
- chromosome
- position
- p_value

and all values are valid.

### When
The CSV file is uploaded and processed.

### Then
The system should accept the file and process the records successfully.

---

## AC-002 - Empty CSV

### Given
An empty CSV file is uploaded.

### When
The system attempts to process the file.

### Then
The file should be rejected.

---

## AC-003 - Missing Required Column

### Given
A CSV file is missing one or more required columns.

Example:

position column is missing.

### When
The system validates the CSV structure.

### Then
The API must reject the file with HTTP 400 and identify every missing required column.

---

## AC-004 - Invalid Position

### Given

position = "hello"

### When
The record is validated.

### Then
The record should be rejected.

Expected reason:

position must be integer

---

## AC-005 - Position Equal to Zero

### Given

position = 0

### When
The record is validated.

### Then
The record should be rejected.

Expected reason:

position must be greater than 0

---

## AC-006 - Negative Position

### Given

`position = -10`

### When

The record is validated.

### Then

The record should be rejected.

Expected reason:

`position must be greater than 0`

---

## AC-007 - Valid p_value

### Given

p_value = 0.5

### When
The record is validated.

### Then
The record should be accepted.

---

## AC-008 - p_value Greater Than 1

### Given

p_value = 1.2

### When
The record is validated.

### Then
The record should be rejected.

Expected reason:

p_value must be between 0 and 1

---

## AC-009 - Negative p_value

### Given

`p_value = -0.1`

### When

The record is validated.

### Then

The record should be rejected.

Expected reason:

`p_value must be between 0 and 1`

---

## AC-010 - Non-Numeric p_value

### Given

p_value = "hello"

### When
The record is validated.

### Then
The record should be rejected.

Expected reason:

p_value must be numeric

---

## AC-011 - Missing variant_id

### Given
variant_id is empty.

### When
The record is validated.

### Then
The record should be rejected.

Expected reason:

variant_id is required

---

## AC-012 - Missing chromosome

### Given
chromosome is empty.

### When
The record is validated.

### Then
The record should be rejected.

Expected reason:

chromosome is required

---

## AC-013 - Invalid File Extension

### Given
A user uploads a file that is not a CSV.

Example:

sample.exe

### When
The upload is processed.

### Then
The file should be rejected.

---

## AC-014 - Explainable Rejection

### Given
A record fails one or more validation rules.

### When
The record is rejected.

### Then
The system should provide a clear reason explaining why the record failed validation.

---

## AC-015 - Unsupported Content Type

### Given

A `.csv` file is submitted with an unsupported content type.

### When

The upload security checks are performed.

### Then

The API must reject the file with HTTP 415 and error code `UPLOAD-003`.

---

## AC-016 - Oversized File

### Given

An uploaded file is larger than 10 MiB.

### When

The upload security checks are performed.

### Then

The API must reject the file with HTTP 413 and error code `UPLOAD-005`.

---

## AC-017 - Binary File Renamed as CSV

### Given

A binary file has been renamed with a `.csv` extension.

### When

The file content is inspected.

### Then

The API must reject the file with HTTP 400 and explain that binary content was detected.

---

## AC-018 - Unsafe Filename

### Given

An uploaded filename contains spaces, unsafe characters or path-traversal components.

### When

The file passes security validation.

### Then

The system must generate a safe randomized stored filename without directory-traversal components.

---

## AC-019 - Database Persistence

### Given

A structurally valid CSV contains accepted and rejected records.

### When

The ingestion completes.

### Then

The system must store:

- Dataset metadata
- File metadata and SHA-256 checksum
- Ingestion-job status and counts
- Accepted records
- Rejected records with clear reasons

The accepted count plus the rejected count must equal the total record count.
