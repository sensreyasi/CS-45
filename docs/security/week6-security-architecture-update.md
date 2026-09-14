# CS-45 Week 6 Security Architecture Update

## 1. Purpose

...your purpose text...

## 2. Updated Local Architecture

The current local architecture is:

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




Main components
FastAPI provides upload and API endpoints.
PostgreSQL stores ingestion metadata, records, provenance, versions, and checkpoints.
Redis acts as the Celery broker and result backend.
Celery executes ingestion work asynchronously.
MinIO provides local S3-compatible object storage.
The browser UI is local-only during the current sprint.
CSV remains supported and JSON/NDJSON are being added as additional ingestion formats.

## 3. Updated Trust Boundaries
TB-04: FastAPI → Redis Queue

...


So yes, **Main components belongs under Section 2: Updated Local Architecture**.

After that, continue the rest of the sections in the same file:

```text
## 3. Updated Trust Boundaries
## 4. Week 6 Threat Register Additions
## 5. Week 6 Security Requirements
## 6. Week 6 Implementation Evidence
## 7. Remaining Security Work
## 8. Current Security Position
