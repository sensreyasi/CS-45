# Database Security Review

## 1. Purpose

This document records the security review of the database and database
access layer for the CS-45 Scientific Data Ingestion Platform.

The review covers:

- Database credential handling
- Database access and least privilege
- SQL injection and query safety
- Input validation
- Transaction handling
- Database network exposure
- Error information handling

---

## 2. Database Components Reviewed

The following database components from the database implementation were reviewed:

- `backend/app/database/connection.py`
- `backend/app/models/database_models.py`
- `backend/app/services/database_service.py`
- `docker-compose.yml`
- `.env.example`

---

## 3. Security Review

### 3.1 Database Credentials

Database connection settings are loaded from environment variables and the
project `.env` file rather than storing the database password directly in
application code.

The database connection requires `POSTGRES_PASSWORD` to be provided and
fails if the password is missing.

**Result: PASS**

**Recommendation:**

- Keep real database credentials only in `.env` or a secure deployment
  secret manager.
- Never commit the real `.env` file to GitHub.
- Keep `.env.example` limited to placeholder values.

---

### 3.2 SQL Injection and Query Safety

The database service uses SQLAlchemy ORM/session operations such as:

- `database_session.get(...)`
- `database_session.add(...)`
- `database_session.add_all(...)`
- `database_session.commit(...)`

No dynamically constructed raw SQL queries were identified in the
database service reviewed.

User-supplied job IDs are also converted and validated using UUID parsing
before database lookup.

**Result: PASS**

**Recommendation:**

Continue using SQLAlchemy ORM or properly parameterised queries when new
database operations are added. Avoid constructing SQL statements by
concatenating user input.

---

### 3.3 Input Validation

The database service performs several validation checks, including:

- UUID validation for ingestion job IDs
- Dataset name validation
- Dataset and file existence checks
- File size validation
- SHA-256 checksum length validation
- Filename non-empty validation
- Allow-list validation for ingestion job statuses
- Positive row-number validation
- Record data type validation
- Non-negative record-count validation
- Validation that accepted and rejected record counts equal the total

**Result: PASS**

**Recommendation:**

Maintain server-side validation even if validation is also performed by
the API or CSV validation components.

---

### 3.4 Transaction and Error Handling

Database write operations use transaction handling through SQLAlchemy.

If a database operation fails, the session is rolled back before the
exception is re-raised.

This reduces the risk of leaving the database session in an invalid
transaction state.

**Result: PASS**

**Recommendation:**

Continue using rollback handling for database write failures and ensure
database sessions are always closed after use.

---

### 3.5 Database Session Management

The database connection layer creates database sessions using SQLAlchemy's
`sessionmaker`.

The `get_db()` function closes the database session in a `finally` block,
ensuring that sessions are released even when an error occurs.

**Result: PASS**

---

### 3.6 Database Least Privilege

The application uses a PostgreSQL account named `app_user`.

Runtime verification on 6 September 2026 showed that this role currently has:

- Superuser privileges
- Database-creation privileges
- Role-creation privileges
- Login privileges

These permissions exceed those required by the application.

**Result: NOT MET**

**Risk:**

An application compromise could provide extensive control over PostgreSQL,
including databases and roles beyond the normal ingestion operations. The
current localhost-only network binding reduces exposure during local
development but does not provide database least privilege.

**Recommendation:**

Before shared or production deployment:

- Create a separate restricted application role.
- Remove superuser, database-creation and role-creation privileges.
- Grant only the required connection and data-operation permissions.
- Use a separate controlled role for schema migrations where appropriate.
- Verify the effective grants with a documented PostgreSQL role query.

---

### 3.7 PostgreSQL Network Exposure

Docker Compose publishes PostgreSQL using:

```text
127.0.0.1:5434 → container port 5432
```

The FastAPI container communicates with PostgreSQL through the private Docker
Compose network using `postgres:5432`.

The localhost binding prevents the published database port from listening on
all host network interfaces. Local processes on the host can still reach it.

**Result: MITIGATED FOR LOCAL MVP**

**Recommendation:**

For shared or production deployment:

- Remove the PostgreSQL host-port mapping unless administrative access requires
  it.
- Keep application-to-database traffic on a private network.
- Restrict administrative database access to trusted sources.
- Apply firewall or cloud security-group controls where applicable.

---

### 3.8 Error Information Handling

The database model includes an `error_message` field for failed ingestion
jobs.

Storing an ingestion failure reason can be useful for troubleshooting.
However, error messages should not contain sensitive information such as:

- Database passwords
- Connection strings
- API keys or tokens
- Filesystem paths
- SQL statements containing sensitive data
- Full stack traces

**Result: NEEDS REVIEW**

**Recommendation:**

Sanitise internal errors before exposing them through API responses or
storing them in user-visible database fields. Detailed stack traces should
remain in controlled server-side logs rather than being returned to API
clients.

---

## 4. Findings Summary

| ID | Finding | Status | Priority |
|---|---|---|---|
| DB-01 | SQLAlchemy ORM used and no raw SQL construction identified | PASS | - |
| DB-02 | Database credentials loaded from environment configuration | PASS | - |
| DB-03 | Database input validation implemented | PASS | - |
| DB-04 | Database transactions use rollback handling | PASS | - |
| DB-05 | Database sessions are closed after use | PASS | - |
| DB-06 | `app_user` has superuser, database-creation and role-creation privileges | NOT MET | High |
| DB-07 | PostgreSQL host port is restricted to `127.0.0.1`; production isolation remains pending | MITIGATED FOR LOCAL MVP | Medium |
| DB-08 | Error messages require protection from sensitive information exposure | NEEDS REVIEW | Medium |

---

## 5. Overall Assessment

The database implementation follows several positive security practices,
including SQLAlchemy ORM usage, server-side validation, transaction rollback,
environment-based credentials and controlled session management.

No obvious SQL injection vulnerability was identified. PostgreSQL network
exposure is mitigated for the local MVP because its published port is bound to
`127.0.0.1`.

Runtime verification confirmed that `app_user` currently has PostgreSQL
superuser, database-creation and role-creation privileges. These permissions
exceed the requirements of the ingestion application.

Before shared or production deployment, the project must replace this account
with a restricted application role, keep PostgreSQL on a private network,
protect deployment secrets and sanitise stored or exposed internal errors.

The current configuration is suitable for an isolated local demonstration but
must not be described as production-ready.
