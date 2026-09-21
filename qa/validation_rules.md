# CSV Validation Rules

## Purpose

These rules define the behaviour of the prototype CSV ingestion pipeline.

The required columns are:

- `variant_id`
- `chromosome`
- `position`
- `p_value`

Additional columns are permitted during the prototype, but the four
required columns must be present.

## File-Level Rules

An uploaded file must:

- Have a `.csv` extension, case-insensitively
- Not be empty
- Be no larger than 10 MiB
- Contain valid UTF-8 text
- Not contain binary null bytes
- Have a valid header
- Use a supported content type
- Have a consistent number of columns in every row

Supported content types are:

- `text/csv`
- `application/csv`
- `application/vnd.ms-excel`
- `text/plain`

## Header Rules

The header must:

- Exist
- Not contain empty column names
- Not contain duplicate column names
- Include all required columns

A missing required column causes the whole file to be rejected.

Example:

`CSV is missing required columns: position`

## Record-Level Rules

### 1. variant_id

Requirements:

- Required
- Must not be empty
- Is processed as text

Valid example:

`rs1001`

Rejection reason:

`variant_id is required`

### 2. chromosome

Requirements:

- Required
- Must not be empty
- Is processed as text

Valid examples:

- `1`
- `2`
- `X`

Rejection reason:

`chromosome is required`

### 3. position

Requirements:

- Required
- Must be an integer
- Must be greater than zero

Valid example:

`12345`

Invalid examples:

- `hello`
- `0`
- `-10`
- Empty value

Rejection reasons:

- `position must be integer`
- `position must be greater than 0`

### 4. p_value

Requirements:

- Required
- Must be numeric
- Must be finite
- Must be between 0 and 1, inclusive

Valid examples:

- `0`
- `0.5`
- `1`

Invalid examples:

- `hello`
- `-0.1`
- `1.2`
- `nan`
- Empty value

Rejection reasons:

- `p_value must be numeric`
- `p_value must be between 0 and 1`

## Processing Outcome

A structurally invalid file is rejected before database persistence.

For a structurally valid CSV:

- Valid records are stored in `accepted_records`
- Invalid records are stored in `rejected_records`
- Each rejected record includes its row number, original data and reason
- Accepted and rejected counts are stored in `ingestion_jobs`
- Accepted count plus rejected count must equal the total count

## Security Response Behaviour

- Invalid extension: HTTP `400`
- Unsupported content type: HTTP `415`
- File larger than 10 MiB: HTTP `413`
- Empty, binary, malformed or invalid UTF-8 file: HTTP `400`

## Duplicate-Record Policy

Duplicate records are currently processed as separate records.

Automatic duplicate or version detection is not part of this MVP and
remains future work.

## Prototype Scope

These rules apply only to the current scientific demonstration schema.
Future versions will support configurable schemas and validation rules.