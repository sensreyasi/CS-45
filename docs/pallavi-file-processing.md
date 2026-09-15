# Pallavi - File Processing Component

## Scope

This component implements format-aware file processing for:

- CSV
- JSON
- NDJSON

The work focuses on bounded processing, format-specific parsing,
validation handoff, rejection handling, batching, and resumable processing.

## CSV Processing

CSV files are processed record by record and grouped into configurable
batches.

The implementation avoids loading the full CSV file into memory.

Existing CSV behaviour and regression tests are preserved.

## Standard JSON Processing

Standard JSON files must contain a top-level array of records.

Example:

```json
[
  {
    "variant_id": "rs1001",
    "position": 12345,
    "p_value": 0.05
  },
  {
    "variant_id": "rs1002",
    "position": 23456,
    "p_value": 0.10
  }
]