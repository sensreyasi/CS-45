# Definition of Done

## Purpose

The Definition of Done defines the minimum conditions that must be satisfied before a CSV ingestion story or feature is considered complete.

## CSV Ingestion Definition of Done

A CSV ingestion story is complete when:

- [ ] A valid CSV file can be uploaded successfully
- [ ] An empty CSV file is rejected
- [ ] A malformed CSV file is rejected
- [ ] Required CSV columns are validated
- [ ] Invalid records are rejected
- [ ] Valid records are accepted
- [ ] Clear rejection reasons are provided
- [ ] Accepted record count is correct
- [ ] Rejected record count is correct
- [ ] Database contains the correct ingestion result
- [ ] Unit tests pass
- [ ] Integration tests pass
- [ ] File upload security checks pass
- [ ] API behaviour has been verified
- [ ] API documentation is updated
- [ ] Code has been reviewed before merging

## Quality Requirements

The feature must:

1. Produce consistent validation results.
2. Clearly identify why a record was rejected.
3. Correctly calculate accepted and rejected record counts.
4. Avoid silently accepting invalid records.
5. Pass all agreed QA tests before being merged.

## Completion Status

A feature should only be marked as Done when all applicable checklist items above have been completed.
