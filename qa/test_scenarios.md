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

- Duplicate rows are identified or observed.
- Record the behaviour for later validation-policy decisions.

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

## Test Summary

| Test ID | Scenario | Expected Result |
|---|---|---|
| TS-001 | Valid CSV | Success |
| TS-002 | Empty CSV | Reject |
| TS-003 | Missing column | Reject / Report |
| TS-004 | Invalid integer | Reject row |
| TS-005 | p_value > 1 | Reject row |
| TS-006 | Duplicate rows | Record observation |
| TS-007 | Invalid extension | Reject |
