# Week 6 Validation Contract

## Owner

Ravi - Configurable Validation and Transformation

## Purpose

This document defines the format-neutral validation contract used by
CSV, JSON and NDJSON processing.

The validation component owns:

- validation rules
- transformations
- rejection reason meaning
- reason codes
- accepted/rejected calculation
- validation fixtures and expected results

The reader and processor remain responsible for record location,
batching and source-format handling.

---

## Validation Interface

The processor supplies one record payload at a time.

Conceptual interface:

```python
validate_record(payload, config) -> error_list
