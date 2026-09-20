# CS-45 Capstone Project

## Scalable Scientific Data Ingestion and Provenance Platform for Drug Discovery

This repository contains the integrated local MVP for the CS-45 capstone project. It provides a browser-based CSV upload interface backed by FastAPI, validation services and PostgreSQL persistence.

## Current MVP Workflow

```text
CSV upload
→ file security validation
→ CSV parsing
→ record validation
→ accepted and rejected record separation
→ PostgreSQL persistence
→ ingestion summary
```

## Implemented Features

### Browser UI and API

* Local browser-based CSV upload interface
* FastAPI health endpoint
* CSV upload endpoint
* Swagger/OpenAPI documentation
* Ingestion summary containing:

  * Job ID
  * Filename
  * Processing status
  * Total records
  * Accepted records
  * Rejected records

* Token-based authentication
* ADMIN and VIEWER role-based access control
* Protected upload, status, retry and rejection endpoints

### CSV Processing

* CSV metadata extraction
* Required-column validation
* Record-level validation for:

  * `variant_id`
  * `chromosome`
  * `position`
  * `p_value`
* Accepted and rejected record separation
* Clear rejection reasons

### PostgreSQL Persistence

* Dataset records
* File metadata
* SHA-256 file checksums
* Ingestion jobs
* Accepted records
* Rejected records
* Alembic schema migration
* Transaction rollback and session management

### File Security

* CSV extension validation
* Content-type validation
* Empty-file rejection
* Binary-content detection
* UTF-8 and CSV structure validation
* Filename sanitisation and randomised server-side names
* Fixed 10 MiB upload limit

### Local Operations

* Dockerized FastAPI and PostgreSQL services
* Container health checks
* Services restricted to `127.0.0.1`
* Backend container runs as a non-root user
* Environment-based database configuration

## Run the Local MVP

Copy the environment template:

```bash
cp .env.example .env
```

Set private values in `.env`. Do not commit this file.

Generate two different authentication tokens by running the following command twice:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Add the generated values to `.env`:

```env
AUTH_ADMIN_TOKEN=<first-generated-token>
AUTH_VIEWER_TOKEN=<second-generated-token>
```

Replace the values inside angle brackets with the generated tokens. The two tokens must be non-empty and different. Also replace the example PostgreSQL, MinIO and object-storage passwords before starting Docker.

Build and start the services:

```bash
docker compose up -d --build --wait
docker compose ps
```

Both containers should report as healthy.

## Access the Application

| Component                 | Address                        |
| ------------------------- | ------------------------------ |
| Browser demonstration UI  | `http://127.0.0.1:8000/`       |
| Swagger API documentation | `http://127.0.0.1:8000/docs`   |
| Health endpoint           | `http://127.0.0.1:8000/health` |

## Demonstrate CSV Ingestion

Open the browser UI and select:

```text
backend/tests/sample_data/mixed_sample.csv
```

Alternatively, upload it with curl:

```bash
curl -X POST \
  -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  -F "file=@backend/tests/sample_data/mixed_sample.csv;type=text/csv" \
  http://127.0.0.1:8000/api/files/upload
```

Expected ingestion summary:

```text
Status: completed
Total records: 8
Accepted records: 4
Rejected records: 4
```

The response also returns a unique ingestion job ID, which can be verified in PostgreSQL.

## Automated Testing

The automated suite covers:

* API behaviour
* File-upload security
* CSV parsing
* Record validation
* Database services
* End-to-end PostgreSQL persistence
* Browser UI and static assets

Run the complete suite:

```bash
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
```

Current verified result:

```text
63 passed
```

A non-blocking Starlette `TestClient` deprecation warning may also be displayed.

## API Endpoints

| Method | Endpoint            | Purpose                                    |
| ------ | ------------------- | ------------------------------------------ |
| `GET`  | `/`                 | Serve the local demonstration UI           |
| `GET`  | `/health`           | Report backend health                      |
| `POST` | `/api/files/upload` | Validate, process and persist a CSV upload |
| `GET`  | `/docs`             | Display Swagger documentation              |

## Project Structure

```text
backend/
├── alembic/
├── app/
│   ├── api/
│   ├── database/
│   ├── models/
│   ├── schemas/
│   ├── services/
│   ├── static/
│   └── main.py
├── tests/
├── Dockerfile
└── requirements.txt

docs/
├── database/
└── security/
```

## Documentation

* [Database Design](docs/database/database-design.md)
* [Local MVP Runbook](docs/database/mvp-runbook.md)
* [Security Documentation](docs/security/README.md)
* [Week 4 Security Assessment](docs/security/week4-security-assessment.md)
* [API Security Review](docs/security/api-security-review.md)
* [Database Security Review](docs/security/database-security-review.md)
* [Authentication and RBAC Design](docs/security/auth-rbac-design.md)

## Current Security Position

The implemented controls are appropriate for an isolated local MVP demonstration. The application must not be described as publicly deployable or production-ready.

The current PostgreSQL `app_user` has excessive privileges and must be replaced with a restricted application role before shared or production deployment.

## Known MVP Limitations

* Only CSV files are currently supported.
* Validation uses the prototype scientific schema.
* Processing is synchronous.
* One dataset is created automatically for each upload.
* The browser interface is a local demonstration UI.
* Authentication uses local static bearer tokens for the MVP; integration with a production identity provider remains pending.
* Asynchronous workers and cloud deployment are not implemented.
* Rate limiting, TLS and production network controls remain pending.
