# Week 6 Validation Contract

## Owner

Ravi - Configurable Validation and Transformation

## Purpose

This document defines the format-neutral validation contract for CSV, JSON and NDJSON ingestion.

Ravi's validation component owns:

- configurable validation rules
- transformations
- structured rejection reasons
- reason codes
- accepted/rejected calculation
- shared validation fixtures and expected results

The reader and processor remain responsible for record location, source format and batching.

## Validation Interface

The processor supplies one payload dictionary at a time.

Interface:

validate_record(payload, config) -> error_list

For the file processor use:

build_validator(config)

The returned validator can be passed directly to process_file().

## Validation Configuration

Validation rules are represented by ValidationConfig instead of being hard-coded.

The existing scientific configuration contains:

- variant_id: required string
- chromosome: required string
- position: required integer, minimum 1
- p_value: required float, minimum 0, maximum 1

The configuration has a version identifier:

validation-v1

## Transformations

Supported transformations are:

- trim whitespace
- blank string to null
- configured field rename
- type casting

Supported types are:

- string
- integer
- float
- boolean

## Missing and Null Behaviour

Missing and null values are different.

Missing required field:

REQUIRED_FIELD

Explicit null where null is not permitted:

NULL_NOT_ALLOWED

## Structured Validation Error

A validation error contains:

- field_path
- reason_code
- message
- value_preview

Example:

field_path: p_value
reason_code: MAXIMUM_VALUE
message: Value must be less than or equal to 1
value_preview: "1.2"

`value_preview` is optional. When included, it must be converted to
text, limited to 200 characters, and redacted for sensitive fields.
The full raw record must not be included in the error object.

Nested JSON fields use dot notation, for example:

gene.score

## Validation Reason Codes

Current validator reason codes:

- REQUIRED_FIELD
- NULL_NOT_ALLOWED
- INVALID_TYPE
- MINIMUM_VALUE
- MAXIMUM_VALUE

Reader-level errors may also include:

- PARSE_ERROR
- UNSUPPORTED_STRUCTURE

## Accepted Record

A record is accepted only when:

- there are no reader parse errors; and
- there are no validation errors.

## Rejected Record

A record is rejected when one or more parse or validation errors exist.

One record may contain several errors.

Example:

variant_id -> NULL_NOT_ALLOWED
position -> MINIMUM_VALUE
p_value -> MAXIMUM_VALUE

This produces:

processed_count = 1
accepted_count = 0
rejected_count = 1
error_count = 3

Three errors must NOT be counted as three rejected records.

## Count Rules

The processor must satisfy:

processed_count = accepted_count + rejected_count

rejected_count counts rejected records.

error_count counts individual rejection reasons.

Therefore error_count may be greater than rejected_count.

## Format-Neutral Behaviour

After parsing, equivalent logical records must produce equivalent validation results for:

- CSV
- JSON
- NDJSON

Automated tests verify this behaviour.

## JSON Behaviour

Normal JSON currently uses a top-level array of record objects.

Malformed JSON documents fail safely through JSONParseError.

## NDJSON Behaviour

NDJSON contains one JSON object per non-empty physical line.

The reader preserves:

- record_index
- source_line

Blank lines are ignored.

A malformed individual line produces PARSE_ERROR while later valid lines can continue.

## Shared Fixtures

Fixtures are stored in:

tests/fixtures/validation/

They cover:

- valid data
- mixed data
- all-invalid data
- multiple errors on one record
- missing/null/type errors
- nested fields
- malformed JSON
- valid NDJSON
- mixed NDJSON
- malformed NDJSON lines
- equivalent CSV/JSON/NDJSON records

Expected results are stored in:

tests/fixtures/validation/expected_results.json

The manifest records:

- accepted count
- rejected-record count
- error count
- reason codes

## Integration Responsibilities

Pallavi:
Uses build_validator(config) with the format-neutral processor.

Mayur:
Stores structured validation errors and keeps rejected-record count separate from error count.

Sreya:
Uses the structured errors in API and UI rejection responses.

Yuze:
Uses the shared fixtures and expectation manifest for integration and regression tests.

## Backward Compatibility

validate_record(record)

preserves the original Week 5 string-error behaviour.

validate_record(record, config)

uses the Week 6 configurable structured-error behaviour.
