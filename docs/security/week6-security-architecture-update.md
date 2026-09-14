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
