# QA Test Scenarios

## Purpose

These test scenarios verify the expected behaviour of the prototype CSV ingestion and validation process.

---

## TS-001 - Valid CSV

### Test Data

```csv
variant_id,chromosome,position,p_value
rs1001,1,12345,0.05
rs1002,2,45231,0.001
```

### Steps

1. Upload the valid CSV file.
2. Allow the system to process the file.
3. Review the validation result.

### Expected Result

- File is accepted.
- Records are processed successfully.
- Records are counted as accepted.

---

## TS-002 - Empty CSV

### Test Data

Empty CSV file.

### Steps

1. Upload an empty CSV file.
2. Start processing.

### Expected Result

- File is rejected.
- The system should provide an understandable rejection reason.

---

## TS-003 - Missing Required Column

### Test Data

```csv
variant_id,chromosome,p_value
rs1001,1,0.05
```

The `position` column is missing.

### Steps

1. Upload the CSV file.
2. Validate the file structure.

### Expected Result

- Missing column is detected.
- File is rejected or the missing column is clearly reported.

---

## TS-004 - Invalid Integer

### Test Data

```csv
variant_id,chromosome,position,p_value
rs1001,1,hello,0.05
```

### Steps

1. Upload the CSV file.
2. Validate the record.

### Expected Result

- Record is rejected.
- Rejection reason should state:

```text
position must be integer
```

---

## TS-005 - p_value Greater Than 1

### Test Data

```csv
variant_id,chromosome,position,p_value
rs1001,1,12345,1.2
```

### Steps

1. Upload the CSV file.
2. Validate the record.

### Expected Result

- Record is rejected.
- Rejection reason should indicate that `p_value` must be between 0 and 1.

---

## TS-006 - Duplicate Rows

### Test Data

```csv
variant_id,chromosome,position,p_value
rs1001,1,12345,0.05
rs1001,1,12345,0.05
```

### Steps

1. Upload the CSV file containing duplicate records.
2. Process the file.
3. Review the result.

### Expected Result

- Both duplicate rows are currently processed independently.
- The MVP does not currently reject duplicate records.
- Duplicate and version detection is recorded as future work.

---

## TS-007 - Invalid File Extension

### Test Data

```text
sample.exe
```

### Steps

1. Attempt to upload a non-CSV file.
2. Review the upload response.

### Expected Result

- File is rejected.
- Only CSV files should be accepted during the prototype stage.

---

---

## TS-008 - Unsupported Content Type

### Test Data

A `.csv` filename uploaded with an unsupported content type such as
`application/zip`.

### Steps

1. Select the disguised CSV file.
2. Upload the file through the API.
3. Review the HTTP response.

### Expected Result

- The file is rejected.
- The API returns HTTP 415.
- The response contains error code `UPLOAD-003`.

---

## TS-009 - Oversized File

### Test Data

A file larger than 10 MiB.

### Steps

1. Select the oversized CSV file.
2. Upload the file through the API.
3. Review the HTTP response.

### Expected Result

- The file is rejected.
- The API returns HTTP 413.
- The response contains error code `UPLOAD-005`.

---

## TS-010 - Binary File Renamed as CSV

### Test Data

A binary file renamed with a `.csv` extension.

### Steps

1. Select the disguised binary file.
2. Upload the file through the API.
3. Review the HTTP response.

### Expected Result

- The file is rejected.
- The API returns HTTP 400.
- The response explains that binary content was detected.

## Test Summary

| Test ID | Scenario | Expected Result |
|---|---|---|
| TS-001 | Valid CSV | Accept |
| TS-002 | Empty CSV | Reject |
| TS-003 | Missing required column | Reject and report column |
| TS-004 | Invalid position | Reject record |
| TS-005 | p_value greater than 1 | Reject record |
| TS-006 | Duplicate rows | Accept separately; record limitation |
| TS-007 | Invalid extension | Reject with HTTP 400 |
| TS-008 | Unsupported content type | Reject with HTTP 415 |
| TS-009 | File larger than 10 MiB | Reject with HTTP 413 |
| TS-010 | Binary file renamed as CSV | Reject with HTTP 400 |
