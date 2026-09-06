# QA Checklist

## Purpose

This checklist is used to verify that the CSV ingestion and validation process meets the agreed quality requirements.

---

## CSV File Checks

- [ ] Valid CSV file can be uploaded
- [ ] Empty CSV file is rejected
- [ ] Malformed CSV file is rejected
- [ ] Missing required columns are detected
- [ ] Invalid file extension is rejected

---

## Required Columns

The following columns must exist:

- [ ] variant_id
- [ ] chromosome
- [ ] position
- [ ] p_value

---

## variant_id Checks

- [ ] variant_id exists
- [ ] variant_id is not empty
- [ ] Empty variant_id is rejected

---

## chromosome Checks

- [ ] chromosome exists
- [ ] chromosome is not empty
- [ ] Empty chromosome is rejected

---

## position Checks

- [ ] Positive integer is accepted
- [ ] Zero is rejected
- [ ] Negative value is rejected
- [ ] Text value is rejected
- [ ] Empty value is rejected

---

## p_value Checks

- [ ] p_value = 0 is accepted
- [ ] p_value = 0.5 is accepted
- [ ] p_value = 1 is accepted
- [ ] p_value greater than 1 is rejected
- [ ] Negative p_value is rejected
- [ ] Non-numeric p_value is rejected
- [ ] Empty p_value is rejected

---

## Rejection Checks

- [ ] Invalid records are rejected
- [ ] Rejection reason is clearly provided
- [ ] Rejection reason identifies the failed field
- [ ] System does not only return a generic "Error"

---

## Count Verification

- [ ] Total record count is correct
- [ ] Accepted record count is correct
- [ ] Rejected record count is correct
- [ ] Accepted + rejected count equals total count

---

## Database Verification

- [ ] Ingestion result is stored correctly
- [ ] Accepted count matches database result
- [ ] Rejected count matches database result

---

## Security Verification

- [ ] Invalid extension is rejected
- [ ] File upload security checks pass
- [ ] Unsafe filenames are handled correctly

---

## Testing Verification

- [ ] Unit tests pass
- [ ] Integration tests pass
- [ ] Validation results match expected results
