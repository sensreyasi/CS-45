# W9-SRE-01 Schema Configuration API and Integration Contract

## Status

Owner: Sreya  
Branch: `feature/sreya-w9-schema-contract`  
Baseline: latest stable `main` at branch creation  
Scope: contract only; no final persistence migration and no TSV parser

## Purpose

Freeze the Week 9 API boundary for reusable schema configuration before the
database, validation, TSV processing and UI implementations diverge.

This contract extends the existing ingestion platform without redesigning the
Week 8 identity/authorization implementation.

## Configuration representation

A schema configuration version contains a format-neutral ingestion definition:

- name and description at the configuration resource level;
- source format: `CSV`, `TSV`, `JSON` or `NDJSON`;
- delimiter for delimited formats;
- header presence;
- character encoding;
- expected source fields;
- source-to-target field mappings;
- target data types;
- required and nullable flags;
- validation-rule declarations;
- transformation declarations;
- immutable version identity;
- active/inactive state;
- creator subject;
- creation timestamp.

Supported target data types in this contract are `string`, `integer`,
`float` and `boolean`, matching the existing validation vocabulary.

### TSV example

```json
{
  "name": "clinical-sample-schema",
  "description": "Configuration for clinical sample ingestion",
  "format": "TSV",
  "delimiter": "\t",
  "has_header": true,
  "encoding": "utf-8",
  "fields": [
    {
      "source_name": "sample_id",
      "target_name": "sample_id",
      "data_type": "string",
      "required": true,
      "nullable": false
    },
    {
      "source_name": "age",
      "target_name": "patient_age",
      "data_type": "integer",
      "required": true,
      "nullable": false
    }
  ],
  "validation_rules": [],
  "transformations": []
}
```

The OpenAPI component schema also carries examples for CSV, TSV, JSON and
NDJSON.

## Validation rules frozen by this contract

- TSV delimiter must be exactly one tab character.
- CSV delimiter, when supplied, must be exactly one character.
- JSON and NDJSON must not carry a delimiter.
- Source field names must be unique.
- Target field names must be unique.
- A field marked `required=true` cannot simultaneously be nullable.
- At least one field definition is required.
- Configuration versions are immutable API snapshots.

## API contract

| Endpoint | Purpose | Authorization |
| --- | --- | --- |
| `POST /api/v1/schema-configurations` | Create a configuration | ADMIN |
| `GET /api/v1/schema-configurations` | List accessible configurations | Authenticated user |
| `GET /api/v1/schema-configurations/{id}` | Retrieve one accessible configuration | Authorized user |
| `POST /api/v1/schema-configurations/{id}/versions` | Create a new immutable version | ADMIN |
| `POST /api/v1/schema-configurations/{id}/validate-sample` | Test sample records | ADMIN |

The contract router is deliberately not mounted in the production application
yet. It reuses the existing verified Week 8 `Principal` dependency and exposes
mockable repository/validator dependencies for isolated tests.

## Upload integration contract

The existing upload flow remains backward-compatible during transition.

The only new selection value that the upload/API layer should carry forward is:

```text
schema_configuration_version_id: UUID | None
```

When the value is absent, existing upload behavior remains valid.

When it is present, later integration must attach the exact selected version ID
to the ingestion job:

```python
create_ingestion_job(
    ...,
    schema_configuration_version_id=selected_version_id,
)
```

The worker must resolve that immutable version. It must not silently switch to
whatever configuration version is currently active.

## Service interfaces

`SchemaConfigurationReader` defines:

- listing configurations visible to one authenticated subject;
- retrieving one accessible configuration;
- resolving an exact immutable configuration version.

`SchemaConfigurationWriter` defines:

- creating a configuration using `principal_sub` as creator/audit identity;
- creating a new immutable version using `principal_sub`.

`SchemaConfigurationValidator` defines mockable sample validation.

These interfaces contain no SQLAlchemy model types.

## Error contract

| Situation | Response |
| --- | ---: |
| Missing or invalid authentication | 401 |
| VIEWER attempts configuration mutation | 403 |
| Configuration missing or inaccessible | 404 |
| Invalid field definition or unsupported type/format | 422 |
| Duplicate configuration name in the permitted scope | 409 |
| TSV delimiter is not exactly a tab | 422 |
| Upload selects an inactive/deleted configuration version | 409 |

The inactive/deleted selection response is frozen as **409 Conflict** for this
contract. A later implementation should not change it silently.

## Security and compatibility constraints

- No JWT, bearer token, password or credential is stored by the contract.
- Creator identity is the already-verified principal subject only.
- Existing Week 8 authorization code is reused, not modified.
- Existing CSV, JSON and NDJSON behavior must remain compatible.
- The final database schema and TSV reader are intentionally outside this PR.

## Contract test command

From `backend/`:

```bash
python -m pytest -q tests/test_w9_schema_configuration_contract.py
```

The tests require no real PostgreSQL database and use in-memory/mock-backed
contract dependencies.
