# CSV Validation Rules

## Purpose

These validation rules are used for the prototype CSV ingestion pipeline.

The expected CSV columns are:

- variant_id
- chromosome
- position
- p_value

These rules are for the prototype test dataset only.

---

## 1. variant_id

### Requirements

- Required
- Must not be empty
- Must be a string

### Valid Example

```text
rs1001
