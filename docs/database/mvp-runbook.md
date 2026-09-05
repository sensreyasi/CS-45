# CS-45 Local Ingestion MVP Runbook

## Current MVP

The MVP supports this workflow:

```text
CSV upload
→ FastAPI
→ CSV parsing
→ record validation
→ PostgreSQL persistence
→ ingestion summary response
```

It stores:

- Dataset information
- Uploaded-file metadata
- SHA-256 checksum
- Ingestion job status and counts
- Accepted records
- Rejected records and rejection reasons

## Prerequisites

Install:

- Git
- Docker Desktop
- DBeaver Community Edition (optional)

## First-Time Setup

Clone the repository and enter the project folder:

```bash
git clone https://github.com/sensreyasi/CS-45.git
cd CS-45
```

Create a private environment file:

```bash
cp .env.example .env
```

Open `.env` and replace:

```env
POSTGRES_PASSWORD=CHANGE_ME
```

with a private local password.

Never commit `.env`.

## Start the System

Open Docker Desktop and wait until Docker is running.

Run:

```bash
docker compose up -d --build
```

Check the services:

```bash
docker compose ps
```

Both services should report `healthy`:

- `cs45-backend`
- `cs45-postgres`

## Open Swagger

Open:

```text
http://localhost:8000/docs
```

Use:

```text
POST /api/files/upload
```

Select a CSV file and click **Execute**.

## Test with the Mixed Sample

From the project root:

```bash
curl -X POST \
  -F "file=@backend/tests/sample_data/mixed_sample.csv;type=text/csv" \
  http://localhost:8000/api/files/upload
```

Expected counts:

```text
Total records: 8
Accepted records: 4
Rejected records: 4
Status: completed
```

## Verify PostgreSQL

Run:

```bash
docker exec cs45-postgres psql \
  -U app_user \
  -d genengine \
  -c "SELECT job_id, status, total_records, accepted_records, rejected_records FROM ingestion_jobs ORDER BY created_at DESC LIMIT 5;"
```

DBeaver can connect using:

```text
Host: localhost
Port: 5434
Database: genengine
Username: app_user
Password: value from your private .env file
```

## Run Automated Tests

Create and activate a Python virtual environment, install dependencies, and run:

```bash
cd backend
python -m pip install -r requirements.txt
python -m pytest -v
```

Current expected result:

```text
30 passed
```

The database container must be running for the database integration tests.

## View Logs

Backend logs:

```bash
docker compose logs --tail=100 backend
```

PostgreSQL logs:

```bash
docker compose logs --tail=100 postgres
```

## Stop the System Safely

Stop containers while preserving PostgreSQL data:

```bash
docker compose down
```

Do not add `-v` unless you intentionally want to delete the local database volume.