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

The application is configured to use a dedicated PostgreSQL account named
`app_user`.

However, the repository does not currently define or document the actual
PostgreSQL privileges granted to this account.

No `GRANT`, `CREATE ROLE`, `CREATE USER`, or equivalent privilege
configuration was identified in the project files reviewed.

Therefore, least-privilege access cannot currently be verified.

**Result: NEEDS VERIFICATION**

**Recommendation:**

Review the actual PostgreSQL role permissions before production deployment.
The application account should have only the permissions required for the
application's database operations and should not use a PostgreSQL
superuser account.

---

### 3.7 PostgreSQL Network Exposure

The Docker Compose configuration maps the PostgreSQL container port to
host port `5434`.

This may be required for local development, but exposing the database port
is a security consideration for production deployments.

**Result: NEEDS REVIEW**

**Recommendation:**

For production deployment, PostgreSQL should not be unnecessarily exposed
to external networks. Database access should be restricted to the
application and trusted administrative connections.

For local development, the database port should preferably be limited to
local host access where practical.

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
| DB-06 | PostgreSQL least-privilege permissions are not documented or verified | NEEDS VERIFICATION | Medium |
| DB-07 | PostgreSQL host port is exposed by Docker Compose | NEEDS REVIEW | Medium |
| DB-08 | Error messages require protection from sensitive information exposure | NEEDS REVIEW | Medium |

---

## 5. Overall Assessment

The reviewed database implementation follows several good security
practices, including SQLAlchemy ORM usage, server-side input validation,
transaction rollback handling, environment-based credential configuration,
and controlled database session management.

No obvious SQL injection vulnerability was identified in the database
service reviewed.

The main outstanding security items are verification of PostgreSQL
least-privilege permissions, review of database network exposure, and
ensuring that internal database errors are not exposed to API users.

These items should be addressed or verified before production deployment.
