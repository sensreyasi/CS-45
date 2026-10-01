# W9-ADI-07 Step 3 - Migration and Database Security Gates

## Status

Implementation prepared and validated on `feature/aditya-w9-runtime-ci`.

Final Week 9 validation is pending Mayur's migration and database models. At
the time of preparation, the latest migration available on this branch is
`a1352cd1a644` and no schema-configuration tables are present.

The available migration chain and role controls were validated on 1 October
2026 using a disposable PostgreSQL 16 container. The container used synthetic
credentials, did not mount a persistent volume and was removed after testing.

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
- cannot create a table;
- cannot alter an application table;
- cannot drop an application table.

The DDL-denial tests run inside transactions. If a forbidden statement is
unexpectedly accepted, the transaction is rolled back before the test fails.

## Final validation required after Mayur's integration

The following work cannot be completed until the Week 9 migration is present:

- confirm the Week 8 migration revision used as the populated-database start;
- upgrade a Week 8-populated database to the Week 9 head;
- confirm historical ingestion jobs remain readable;
- verify the application role can perform approved operations on
  `schema_configurations`, `schema_configuration_versions`, `schema_fields`
  and their required sequences;
- confirm the application role still cannot create, alter or drop those
  objects;
- record the Week 9 revision IDs and CI evidence.

## Evidence table

| Check | Current status | Required evidence |
| --- | --- | --- |
| Clean-database upgrade | PASS for current head `a1352cd1a644` | Alembic upgraded both available revisions |
| Downgrade and re-upgrade | PASS for current head | Downgrade to `06a66b5e483e` and re-upgrade succeeded |
| Model/schema consistency | PASS for current head | `alembic check` reported no new upgrade operations |
| Populated Week 8 upgrade | Blocked by Week 8/9 migration availability | Starting revision, seed evidence and successful upgrade |
| Runtime role attributes | PASS | Included in 7 passing role tests |
| Runtime schema `CREATE` denied | PASS | Included in 7 passing role tests |
| Runtime table `ALTER` denied | PASS | Included in 7 passing role tests |
| Runtime table `DROP` denied | PASS | Included in 7 passing role tests |
| New configuration-table access | Blocked by Mayur's schema | Passing allowed-operation tests |

## Jira evidence notes

Attach evidence only from the feature branch or its pull request. Record the
commit hash, migration revisions and test counts. Do not attach credentials,
database URLs or unsanitised exception output.
