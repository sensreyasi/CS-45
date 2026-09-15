# CS-45 Week 6 Security Architecture Update

## 1. Purpose

This document extends the Week 4 security assessment for the Week 6 asynchronous ingestion architecture.

The Week 4 assessment remains the original security baseline. This update records the additional services, trust boundaries, threats, and controls introduced by Redis, Celery, MinIO, asynchronous processing, JSON/NDJSON ingestion, checkpointing, and local rejection-result display.

## 2. Updated Local Architecture

The diagram below combines verified local infrastructure with planned Phase 2 integration.

Verified: synchronous CSV ingestion, PostgreSQL persistence, Redis/Celery test-task execution, backend-to-MinIO health connectivity, CSV/JSON/NDJSON reader support, and the Week 6 persistence foundation for provenance, versioning, and checkpoints.

Pending final integration verification: complete asynchronous end-to-end ingestion, worker-driven use of the persistence/checkpoint services, authenticated application-level MinIO upload/download, and the final cross-feature integration with validation, storage outputs, and UI rejection handling.

![CS-45 Week 6 Security Architecture](Week6_Security_architecture.png)

```text
User / Administrator
        |
        v
Local Browser UI / Swagger
        |
        v
FastAPI Backend
   |        |        |
   |        |        |
   v        v        v
PostgreSQL Redis    MinIO
              |
              v
        Celery Worker
              |
              v
     Ingestion Processing
        |           |
        v           v
   Accepted      Rejected
    Records       Records
        \           /
         \         /
          v       v
          PostgreSQL
```

### Main Components

- FastAPI provides upload and API endpoints.
- PostgreSQL stores ingestion metadata and accepted/rejected records. Provenance, versioning, and checkpoint support is implemented in the current persistence foundation; final worker-driven use remains subject to end-to-end integration verification.
- Redis acts as the Celery broker and result backend.
- Celery successfully executes the cs45.ping test task through Redis. The existing CSV upload still uses synchronous ingestion.
- MinIO provides local S3-compatible object storage. Backend connectivity is verified; authenticated application upload/download remains unverified.
- The browser UI is local-only during the current sprint.
- CSV ingestion is verified. CSV, JSON and NDJSON reader support is implemented in the current integration foundation. Complete asynchronous end-to-end use of these readers remains pending final worker integration.
### Celery Integration Requirement

The current shared Celery configuration provides the Redis broker, Redis result backend, startup retry configuration, and the infrastructure test task.

When PR #7 is integrated, the final Celery application must also retain Sreya's ingestion-task registration and serialization configuration, including:

`include=["app.tasks.ingestion_tasks"]`

The final integration must preserve both configuration sets rather than replacing either implementation.

## 3. Updated Trust Boundaries

![CS-45 Week 6 Trust Boundaries](Week6_Trust_boundaries.png)

These boundaries cover both current infrastructure and planned Phase 2 flows. Controls listed below are requirements or proposals unless explicitly supported by the verification evidence in Section 6. No host port mapping does not, by itself, restrict access between services sharing the Docker network.

### TB-04: FastAPI → Redis Queue

A test task was submitted from the backend container through Redis. Submission from an ingestion API endpoint remains unverified.

**Main risks:**
- Queue manipulation
- Unauthorised task submission
- Malformed task messages
- Denial of service through excessive queued jobs

**Main controls:**
- Redis is not exposed through a host port.
- Redis communication remains inside the Docker Compose network.
- Only application services should submit Celery tasks.
- Task payloads should contain identifiers rather than sensitive raw data where possible.

### TB-05: Redis → Celery Worker

Celery workers consume queued tasks from Redis.

**Main risks:**
- Duplicate task execution
- Malicious or manipulated jobs reaching the worker
- Worker resource exhaustion
- Worker acting with excessive privileges

**Main controls:**
- Idempotent processing should be used where possible.
- Job status and checkpoint state should prevent unsafe duplicate processing.
- Worker access should be limited to required services.
- Resource limits should be defined for large-file processing.

### TB-06: Application / Worker → MinIO

Uploaded files and generated outputs may be stored in MinIO.

**Main risks:**
- Storage credential exposure
- Unauthorised object access
- Object overwrite or tampering
- Sensitive results exposed through incorrect bucket permissions

**Main controls:**
- MinIO is bound only to localhost for the current local MVP.
- Credentials are stored in `.env`.
- `.env.example` contains placeholders only.
- Application-level storage credentials should use least privilege before shared deployment.
- Object names should not directly trust user-supplied paths.

### TB-07: Worker → PostgreSQL Checkpoint and Provenance Data

The persistence foundation for job state, provenance, accepted/rejected records, and checkpoints is implemented. Final worker-driven use of these services remains unverified until the complete asynchronous ingestion workflow is integrated and tested.

**Main risks:**
- Duplicate writes
- Inconsistent checkpoint state
- Corrupted provenance
- Over-privileged database access

**Main controls:**
- Transaction-safe database operations
- Job identifiers and version metadata
- Checkpoint validation
- Database least privilege before production deployment

### TB-08: Untrusted JSON / NDJSON → Processing Pipeline

JSON and NDJSON records are considered untrusted input.

**Main risks:**
- Deeply nested objects
- Oversized individual records
- Malformed JSON
- Excessive memory or CPU usage
- Unexpected field structures

**Main controls:**
- Streaming or bounded-memory parsing
- Record-size limits
- Controlled parser failures
- Format-specific validation
- Schema and field validation before accepted storage

### TB-09: Rejection Results → Local UI

This boundary covers the planned Phase 2 rejection-results UI. Safe rendering of JSON/NDJSON rejection results remains unverified.

**Main risks:**
- Sensitive internal information shown to the user
- Script-like values rendered unsafely
- Raw exception messages exposed
- Untrusted record values displayed without escaping

**Main controls:**
- Use controlled rejection messages.
- Do not return stack traces or credentials.
- Escape or safely render user-controlled values.
- Avoid rendering raw HTML from uploaded data.

## 4. Week 6 Threat Register Additions

| ID | Asset / Component | Threat | Likelihood | Impact | Risk | Proposed Control | Status |
|---|---|---|---|---|---|---|---|
| TR-016 | Redis | Queue manipulation or unauthorised task submission | Medium | High | High | Internal-only Docker network and restricted service access | Partially implemented |
| TR-017 | Celery Worker | Duplicate task execution causes duplicate writes | Medium | High | High | Idempotency, job-state checks, checkpoints | Planned; implementation status unconfirmed |
| TR-018 | Celery Worker | Worker has excessive service privileges | Medium | High | High | Least-privilege service credentials | Open |
| TR-019 | MinIO | Storage credentials exposed | Medium | High | High | `.env`, ignored secrets, placeholder-only `.env.example` | Implemented for local MVP |
| TR-020 | MinIO | Unauthorised object access or overwrite | Medium | High | High | Restricted access and least-privilege storage account | Planned; implementation status unconfirmed |
| TR-021 | JSON / NDJSON | Malicious or malformed structured input | High | High | High | Streaming parser, validation, controlled errors | Planned; implementation status unconfirmed |
| TR-022 | JSON / NDJSON | Deep nesting or oversized record causes resource exhaustion | Medium | High | High | Record-size and resource limits | Open |
| TR-023 | Rejection UI | Sensitive rejection information exposed | Medium | High | High | Safe error messages and output filtering | Planned; implementation status unconfirmed |
| TR-024 | Rejection UI | Script-like uploaded values rendered unsafely | Medium | High | High | Output escaping and safe rendering | Planned; implementation status unconfirmed |
| TR-025 | Background processing | Sensitive data written to logs | Medium | Medium | Medium | Log filtering and no credential/raw-sensitive logging | Open |
| TR-026 | PostgreSQL checkpoints | Corrupted or inconsistent checkpoint state | Medium | High | High | Transactions and checkpoint validation | Planned; implementation status unconfirmed |
| TR-027 | Async processing | Queue flooding causes denial of service | Medium | High | High | Rate limiting, queue controls, worker resource limits | Backlog |

## 5. Week 6 Security Requirements

### SEC-015 — Protect Queue Infrastructure

Redis must not be unnecessarily exposed outside the local application network.

**Acceptance criteria:**
- Redis has no host port mapping.
- Only required application services connect to Redis.
- Queue configuration does not contain real secrets in source code.

### SEC-016 — Safe Background Task Execution

Background ingestion tasks should tolerate retries and duplicate delivery safely.

**Acceptance criteria:**
- Duplicate task execution does not create duplicate accepted results.
- Existing job status is checked before unsafe repeated processing.
- Retry behaviour is controlled.

### SEC-017 — Protect Object Storage Credentials

MinIO credentials must not be committed to source control.

**Acceptance criteria:**
- Real credentials remain in `.env`.
- `.env` remains ignored by Git.
- `.env.example` contains placeholders only.

### SEC-018 — Validate JSON and NDJSON Safely

JSON and NDJSON must be treated as untrusted input.

**Acceptance criteria:**
- Malformed documents fail with controlled errors.
- Oversized records are rejected or bounded.
- Deeply nested input cannot consume unbounded resources.
- Invalid records do not enter accepted results.

### SEC-019 — Safe Rejection Reason Display

Rejection reasons shown in the UI must not expose sensitive internal details.

**Acceptance criteria:**
- No stack traces or credentials are shown.
- Rejection messages are controlled and human-readable.
- Uploaded values are safely escaped before browser rendering.

### SEC-020 — Worker Least Privilege

The Celery worker should only access services required for ingestion.

**Acceptance criteria:**
- Worker credentials are scoped to required resources.
- Worker does not receive unnecessary administrative access.
- Production deployment must use restricted database and storage credentials.

### SEC-021 — Security Checks in CI

Security and quality checks should run automatically on repository changes.

**Acceptance criteria:**
- Pytest runs in GitHub Actions.
- Bandit security scanning runs in CI.
- Dependency vulnerability scanning runs in CI.
- Secret scanning runs in CI.
- Code-quality findings are reported.

## 6. Week 6 Implementation Evidence

Current verified evidence includes:

- FastAPI, PostgreSQL, Redis, Celery, and MinIO run together through Docker Compose.
- Health checks are configured for all five services.
- Redis is not exposed through a host port.
- MinIO is bound to localhost in the local environment.
- Celery successfully consumes a test task from Redis and returns `pong`.
- The backend container can reach MinIO over the Docker network.
- Existing CSV ingestion regression remains successful.
- Pytest passes 129 tests locally with 1 non-blocking warning.
- Bandit reports no medium or high severity findings.
- `pip-audit` reports no known dependency vulnerabilities.
- GitHub Actions CI completes successfully after provisioning its PostgreSQL test service.
- Ruff reports remaining project-wide code-quality findings separately.

## 7. Remaining Security Work

The following items require implementation or verification. Progress owned by other teammates must be confirmed before recording it as in progress:

- Authentication and RBAC implementation
- PostgreSQL least-privilege role
- Application-level MinIO least-privilege credentials
- Duplicate-task/idempotency verification
- Final end-to-end JSON/NDJSON integration and resource-limit verification
- Safe rejection-message rendering verification
- Worker resource limits
- Queue flood protection / rate limiting
- Sensitive-log review
- TLS and production deployment controls
- Complete asynchronous ingestion integration using the implemented readers, persistence foundation, validation, storage outputs, and UI flow
- Authenticated MinIO upload/download from the application environment; the HTTP 200 health response proves connectivity only

## 8. Current Security Position

The Week 6 architecture is suitable for local development and integration testing.

Redis, Celery, and MinIO are integrated into the local runtime and CI security checks are operational.

However, the system must not yet be described as production-ready because authentication, least-privilege service accounts, production secret management, TLS, rate limiting, and several JSON/NDJSON and asynchronous-processing controls remain incomplete.
