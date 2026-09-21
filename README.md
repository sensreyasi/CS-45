# CS-45 Capstone Project

## Scalable Scientific Data Ingestion and Provenance Platform for Drug Discovery

This repository contains the integrated local MVP for the CS-45 capstone project. It provides browser and API-based ingestion for CSV, JSON and NDJSON files, asynchronous background processing, PostgreSQL persistence, S3-compatible object storage, validation reporting and provenance support.

## Current MVP Workflow

```text
CSV, JSON or NDJSON upload
→ authentication and file security validation
→ secure raw-file storage in MinIO
→ SHA-256 duplicate and version checks
→ ingestion job queued through Redis
→ Celery worker processes records in batches
→ record validation
→ accepted and rejected record persistence
→ job status, rejection reasons and retry support
```

## Implemented Features

### Browser UI and API

* Local browser-based upload and status interface
* FastAPI health endpoint
* Swagger/OpenAPI documentation
* CSV, JSON and NDJSON upload endpoint
* Asynchronous upload response with a job ID
* Job status and progress reporting
* Paginated rejected-record reporting
* Retry support for failed ingestion jobs
* Token-based authentication
* ADMIN and VIEWER role-based access control
* Protected upload, status, retry and rejection endpoints

### File Processing and Validation

* CSV, JSON and NDJSON readers
* Batch-based processing with bounded memory usage
* Required-column validation
* Configurable validation rules
* Record-level validation for the prototype scientific schema
* Accepted and rejected record separation
* Structured rejection reasons, source lines and reason codes
* Safe handling of malformed input

### Persistence and Provenance

* Dataset and dataset-version records
* File metadata and SHA-256 checksums
* Duplicate-file and new-version detection
* Ingestion jobs and progress counters
* Accepted and rejected records
* Structured validation errors
* Job checkpoints and retry preparation
* Audit-event schema, persistence service and sensitive-detail sanitisation
* Alembic database migrations
* Transaction rollback and failed-upload cleanup

Automatic audit-event emission across all API and worker actions is not yet connected. The audit schema and security utilities are implemented and tested, but runtime event integration remains pending.

### Object Storage and Asynchronous Runtime

* MinIO for local S3-compatible object storage
* Redis as the Celery message broker
* Celery background ingestion worker
* Raw-upload verification
* Failed-upload cleanup
* Local-storage service support for tests and development

### Security Controls

* Extension and content-type validation
* Empty-file rejection
* Binary-content detection
* UTF-8 and supported-format validation
* Filename sanitisation and randomised server-side names
* Fixed 10 MiB upload limit
* Sanitised API rejection messages
* Local static bearer tokens for ADMIN and VIEWER roles
* Gitleaks, Bandit and dependency-vulnerability scanning in CI
* Blocking Ruff checks for changed Python files

### Local Operations

* Dockerized FastAPI, PostgreSQL, Redis, Celery and MinIO services
* Container health checks
* Services restricted to local development interfaces
* Backend container runs as a non-root user
* Environment-based database, authentication and storage configuration

## Run the Local MVP

Copy the environment template:

```bash
cp .env.example .env
```

Set private values in `.env`. Do not commit this file.

Generate two different authentication tokens by running this command twice:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Add the generated values to `.env`:

```env
AUTH_ADMIN_TOKEN=<first-generated-token>
AUTH_VIEWER_TOKEN=<second-generated-token>
```

Replace all example PostgreSQL, MinIO and object-storage credentials before starting Docker. The authentication tokens must be non-empty and different.

Build and start the local services:

```bash
docker compose up -d --build --wait
docker compose ps
```

Confirm that PostgreSQL, the backend, Redis, the Celery worker and MinIO are running. Services with configured health checks should report as healthy.

## Access the Application

| Component | Address |
| --- | --- |
| Browser demonstration UI | `http://127.0.0.1:8000/` |
| Swagger API documentation | `http://127.0.0.1:8000/docs` |
| Health endpoint | `http://127.0.0.1:8000/health` |

## Demonstrate Asynchronous Ingestion

Open the browser UI and select a supported CSV, JSON or NDJSON file.

Alternatively, upload the sample CSV with curl:

Load `AUTH_ADMIN_TOKEN` and `AUTH_VIEWER_TOKEN` into your local shell, then define the authorization scheme:

```bash
AUTH_SCHEME="Authorization: Bearer"
```

```bash
curl -X POST \
  -H "$AUTH_SCHEME $AUTH_ADMIN_TOKEN" \
  -F "file=@backend/tests/sample_data/mixed_sample.csv;type=text/csv" \
  http://127.0.0.1:8000/api/files/upload
```

A successful upload returns HTTP `202 Accepted` with an ingestion job ID.

Use that ID to check the job:

```bash
curl \
  -H "$AUTH_SCHEME $AUTH_VIEWER_TOKEN" \
  http://127.0.0.1:8000/api/v1/ingestions/JOB_ID
```

When processing finishes, retrieve the persisted rejection reasons:

```bash
curl \
  -H "$AUTH_SCHEME $AUTH_VIEWER_TOKEN" \
  "http://127.0.0.1:8000/api/v1/ingestions/JOB_ID/rejections?limit=100&offset=0"
```

## Automated Testing

The automated suite covers:

* API behaviour
* Authentication and role-based access control
* File-upload security
* CSV, JSON and NDJSON parsing
* Batch-based processing
* Record validation
* PostgreSQL persistence
* MinIO-compatible object-storage integration
* Duplicate and version detection
* Asynchronous ingestion status and retry behaviour
* Failure cleanup and checkpoint behaviour
* Rejection-message sanitisation
* Audit persistence and audit-detail sanitisation
* Browser UI and static assets

Run the complete suite:

```bash
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
```

Current locally verified result:

```text
368 passed, 1 warning
```

The warning is a non-blocking Starlette `TestClient` deprecation warning.

## API Endpoints

| Method | Endpoint | Access | Purpose |
| --- | --- | --- | --- |
| `GET` | `/` | Local UI | Serve the demonstration interface |
| `GET` | `/health` | Public | Report backend health |
| `POST` | `/api/files/upload` | ADMIN | Validate, store and queue an upload |
| `GET` | `/api/v1/ingestions/{job_id}` | ADMIN/VIEWER | Return job status and progress |
| `GET` | `/api/v1/ingestions/{job_id}/rejections` | ADMIN/VIEWER | Return paginated rejection reasons |
| `POST` | `/api/v1/ingestions/{job_id}/retry` | ADMIN | Retry an eligible failed job |
| `GET` | `/docs` | Local | Display Swagger documentation |

## Project Structure

```text
backend/
├── alembic/
├── app/
│   ├── api/
│   ├── auth/
│   ├── database/
│   ├── models/
│   ├── schemas/
│   ├── services/
│   ├── static/
│   └── tasks/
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

The current PostgreSQL application role must be reviewed and restricted before any shared or production deployment.

## Known MVP Limitations

* Validation rules remain scoped to the prototype scientific schema.
* Each upload currently creates one ingestion job for one file.
* The browser interface is a local demonstration UI.
* Authentication uses local static bearer tokens rather than a production identity provider.
* Automatic runtime audit-event emission remains pending.
* Cloud deployment is not implemented.
* Rate limiting, TLS and production network controls remain pending.
