# W9-ADI-07 Step 3 - Migration and Database Security Gates

## Status

Integrated with the current Week 9 release candidate on
`feature/aditya-w9-runtime-ci`.

The current Alembic head is `615641db98a8`, which adds schema
configuration persistence and exact ingestion-job configuration-version
linkage. Local validation confirms that the database is at this head and
that SQLAlchemy metadata has no pending upgrade operations.

## Purpose

This work adds repeatable quality gates for:

- W9-ADI-07.3 Alembic migration-cycle validation;
- W9-ADI-07.4 PostgreSQL least-privilege verification.

## Migration-cycle gate

The CI migration stage performs:

1. upgrade from an empty database to the current Alembic head;
2. report the applied revision;
3. downgrade the most recent migration;
4. re-upgrade to the current head;
5. compare SQLAlchemy metadata with the migrated database using
   `alembic check`.

Any failed step stops CI. Once Mayur's Week 9 migration is integrated, the
same gate will exercise that migration as the most recent revision.

## Runtime database-role checks

The application connects as the restricted runtime role. The migration and
bootstrap account remains separate.

The automated tests verify that the runtime role:

- can log in;
- is not a superuser;
- cannot create databases or roles;
- has `USAGE` but not `CREATE` on the `public` schema;
- can access the dataset-permission table and sequence;
- can perform approved operations on the Week 9 configuration tables;
- can use the schema-field sequence;
- cannot create a table;
- cannot alter an application table;
- cannot drop an application table.

The DDL-denial tests run inside transactions. If a forbidden statement is
unexpectedly accepted, the transaction is rolled back before the test fails.

## Integrated Week 9 validation

The integrated checks now verify that:

- the database is at revision `615641db98a8`;
- `alembic check` detects no model/schema drift;
- the restricted runtime role can access approved application tables;
- the runtime role can access `schema_configurations`,
  `schema_configuration_versions` and `schema_fields`;
- the runtime role can use `schema_fields_id_seq`;
- the runtime role still cannot create, alter or drop schema objects;
- Docker Compose preserves migration-before-runtime-role ordering.

The refreshed GitHub Actions run must provide the final upgrade,
downgrade, re-upgrade, Bandit, dependency-audit and Gitleaks evidence.

## Evidence table

| Check | Current status | Evidence |
| --- | --- | --- |
| Current migration head | PASS | `615641db98a8` |
| Model/schema consistency | PASS | No new upgrade operations detected |
| Runtime role attributes | PASS | Non-superuser and no role/database creation |
| Runtime schema `CREATE` denied | PASS | Executable DDL-denial test |
| Runtime table `ALTER` denied | PASS | Executable DDL-denial test |
| Runtime table `DROP` denied | PASS | Executable DDL-denial test |
| Dataset-permission access | PASS | Table and sequence tests |
| Configuration-table access | PASS | Approved table privileges verified |
| Schema-field sequence access | PASS | `schema_fields_id_seq` usage verified |
| Docker Compose configuration | PASS | Compose configuration validated |
| Full backend regression | PASS | 580 passed, 5 skipped |
| Complete migration cycle and security scans | PENDING REFRESHED CI | GitHub Actions evidence required |

## Jira evidence notes

Attach evidence only from the feature branch or its pull request. Record the
commit hash, migration revisions and test counts. Do not attach credentials,
database URLs or unsanitised exception output.
