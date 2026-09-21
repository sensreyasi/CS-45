# Security Documentation

This directory contains the security architecture, threat model, implementation
reviews and security-control evidence for the CS-45 Scientific Data Ingestion
Platform.

## Documents

* [Week 4 Security Assessment](week4-security-assessment.md) — architecture,
  trust boundaries, STRIDE analysis, threat register and current finding status.
* [API Security Review](api-security-review.md) — review of the current FastAPI
  endpoints and implemented upload controls.
* [Database Security Review](database-security-review.md) — database access,
  query safety, network exposure and PostgreSQL privilege review.
* [Authentication and RBAC Design](auth-rbac-design.md) — planned authentication
  flow, roles and backend authorisation requirements.
* [File Upload Security](file-upload-security.md) — implementation details for
  CSV upload validation and secure filename handling.
* [Week 6 Security Architecture Update](week6-security-architecture-update.md) — updated async architecture, trust boundaries, threat register, security requirements, and CI/security evidence for Redis, Celery, MinIO, JSON/NDJSON, and the local rejection UI.

## Architecture Images

* [Security Architecture](security-architecture.png)
* [Trust Boundaries](trust-boundaries.png)
* [Week 6 Security Architecture](Week6_Security_architecture.png)
* [Week 6 Trust Boundaries](Week6_Trust_boundaries.png)

## Current Security Position

The implemented controls support an isolated local MVP demonstration. File
type, content, filename, size, validation and checksum controls are implemented
and tested.

The application is not production-ready. Authentication, role-based access
control, rate limiting, TLS, production network controls and a restricted
PostgreSQL application role remain outstanding.
