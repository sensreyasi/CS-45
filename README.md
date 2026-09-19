# CS-45 Capstone Project

## Scalable Scientific Data Ingestion and Provenance Platform for Drug Discovery

This repository contains the CS-45 scientific-data ingestion platform. The shared `integration/mvp` branch holds the reviewed MVP; Week 6 security, recovery, and API/UI updates are being reviewed in [PR #13](https://github.com/sensreyasi/CS-45/pull/13), [PR #17](https://github.com/sensreyasi/CS-45/pull/17), and the combined **draft integration preview** [PR #18](https://github.com/sensreyasi/CS-45/pull/18). The combined preview is **not** an independently approved release or merge.

### Week 6 implementation preview

On `feature/sreya-week6-auth-integration`, the local preview includes:

- Authenticated FastAPI endpoints with separate ADMIN and VIEWER bearer-token roles. Upload, retry, and interrupted-worker recovery require ADMIN; permitted status and rejection reads accept either role.
- Asynchronous CSV, JSON, and NDJSON ingestion using a Celery worker, PostgreSQL checkpoints and metadata, and MinIO object storage. Uploaded data has format and content-type checks and a configurable upload-size limit (10 MiB by default).
- Idempotent upload handling: identical pending uploads reuse the existing job (HTTP 202), completed duplicates reuse the completed job (HTTP 200), and changed content under the same dataset filename creates a new dataset version.
- Checkpoint-based retry for failed jobs, exclusive-lock protection for interrupted-worker recovery, and record-based rejection pagination in the browser UI.
- Audit logging and security checks for ingestion operations.

These describe the **draft preview branch**, not features already deployed or approved on the shared branch. Local verification and outstanding independent acceptance are documented in [Sreya's Week 6 verification report](qa/week6_sreya_verification.md).

### Local setup for the Week 6 preview

Copy `.env.example` to `.env` if needed. Replace the placeholder PostgreSQL and MinIO credentials and set distinct, private `AUTH_ADMIN_TOKEN` and `AUTH_VIEWER_TOKEN` values in `.env`. Do not commit `.env` or share credentials or tokens. The Compose backend receives both authentication settings from `.env`.

From the repository root, build and start the services using `docker compose up -d --build --wait`. Check service status using `docker compose ps`. The local UI, API documentation, and health endpoint are available at `http://127.0.0.1:8000/`, `http://127.0.0.1:8000/docs`, and `http://127.0.0.1:8000/health`, respectively. Services are intended for a trusted local environment, not public deployment.

Upload a sample CSV to `POST /api/files/upload` as multipart form data using an ADMIN bearer token. The endpoint returns an ingestion job ID; processing continues asynchronously. Query `GET /api/v1/ingestions/{job_id}` to check status, `GET /api/v1/ingestions/{job_id}/rejections?limit=50&offset=0` to page through rejected records, or use the UI. ADMIN can call `POST /api/v1/ingestions/{job_id}/retry` for a failed job and `POST /api/v1/ingestions/{job_id}/recover` for an interrupted job when no worker owns its processing lock. Retry and recovery are different operations; do not use recovery for an active worker.

### Checks and acceptance

The preview's 400 backend tests, enforced Ruff, Bandit, dependency audit, database migrations, and secret scan have passed in GitHub Actions. The dated local duplicate/versioning and storage evidence is in [the Week 6 verification report](qa/week6_sreya_verification.md). Independent PR review, controlled integration into `integration/mvp`, and final real-service acceptance on that merged branch remain required before claiming overall Week 6 completion.

### Security and deployment limits

Authentication uses configured local bearer tokens. This local configuration is **not** a production identity service. The PostgreSQL application account still requires a restricted role before shared or production deployment; TLS, rate limiting, and other production network controls also remain outstanding. Do not expose the local demo publicly.

### More documentation

- [Database design](docs/database/database-design.md)
- [Local MVP runbook](docs/database/mvp-runbook.md)
- [Security documentation](docs/security/README.md)
- [QA acceptance criteria](qa/acceptance_criteria.md)
- [Week 6 local verification and remaining approvals](qa/week6_sreya_verification.md)
