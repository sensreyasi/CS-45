# QA Validation Framework

## Ravi - QA Lead / Validation Framework

This folder contains the initial QA and validation framework for the CSV ingestion pipeline.

## Main Responsibilities

- Define CSV validation rules
- Define accepted and rejected records
- Provide clear rejection reasons
- Define acceptance criteria
- Create Definition of Done
- Create QA checklist
- Prepare test scenarios
- Coordinate validation testing with the testing team

## Expected CSV Columns

The prototype CSV contains:

- variant_id
- chromosome
- position
- p_value

Example:

```csv
variant_id,chromosome,position,p_value
rs1001,1,12345,0.05
rs1002,2,45231,0.001
```

## Validation Flow

CSV Upload

↓

Security Check

↓

CSV Parser

↓

QA Validation Rules

↓

Accepted / Rejected Records

↓

Database

↓

Integration Testing

---

## QA Documents

- [Validation Rules](validation_rules.md)
- [Acceptance Criteria](acceptance_criteria.md)
- [Test Scenarios](test_scenarios.md)
- [QA Checklist](qa_checklist.md)
- [Definition of Done](definition_of_done.md)
- [MVP QA Validation Report](mvp_validation_report.md)
