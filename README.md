# CS-45 Capstone Project

## Scalable Scientific Data Ingestion and Provenance Platform for Drug Discovery

This repository contains the prototype backend foundation for the CS-45 capstone project.

## Backend/API Foundation

### Note by Sreya

- Set up the FastAPI backend structure
- Created the FastAPI application
- Implemented `GET /health`
- Implemented `POST /api/files/upload`
- Added basic CSV file extension validation
- Created a structured ingestion response model
- Added unique ingestion `job_id` generation
- Created an ingestion service layer
- Added Swagger/OpenAPI documentation
- Added automated API tests

Current API Endpoints

```text
GET  /health
POST /api/files/upload
```

## Automated Testing

Automated tests have been added for:

- Health endpoint
- Valid CSV file upload
- Rejection of non-CSV file uploads

Current test result:

```text
3 passed
```

## Current Backend Structure

```text
backend/
├── app/
│   ├── api/
│   ├── database/
│   ├── models/
│   ├── schemas/
│   ├── services/
│   └── main.py
├── tests/
├── requirements.txt
└── Dockerfile
```

## Integration Status

The backend/API foundation is prepared for integration with the other team components.

```text
Upload API
    ↓
Ingestion Service
    ↓
CSV Parser
    ↓
Validation
    ↓
Database
```

CSV parsing, validation, and database components will be connected during team integration with the components developed by the respective team members. Further integration will be completed once those components are available.