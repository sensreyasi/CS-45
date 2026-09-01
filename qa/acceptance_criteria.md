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
The system should reject the file or clearly report the missing column.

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

position = -10

### When
The record is validated.

### Then
The record should be rejected.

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

p_value = -0.1

### When
The record is validated.

### Then
The record should be rejected.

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
