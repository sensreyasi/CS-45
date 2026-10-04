# W8-01 — Identity-Based Dataset and Job Authorization Contract

Version: 0.1
Status: Proposed for Mayur and Diksha review; not yet frozen
Owner: Sreya
Accepted Week 6 baseline: `3dc1ba19d26681cb1040a104c507168255d7e43e`
Parent tracking issue: https://github.com/sensreyasi/CS-45/issues/19

## 1. Purpose and implementation boundary

Week 8 adds identity-based dataset and job access to the existing role-based
ingestion API. This document defines the contract and API integration points.
It does not claim that identity authorization is already enforced in the live
application.

W8-02 (Mayur) provides dataset ownership and permission persistence.
W8-03 (Diksha) provides JWT authentication and resource authorization.
W8-01 supplies interfaces that can be tested with mocks before those
implementations are integrated.

## 2. Authenticated principal and JWT claims

After successful JWT signature and configured claim validation, the
authenticated application principal contains:

| Field | Type | Requirement |
| --- | --- | --- |
| `sub` | string | Required; non-empty, stable identity for one user |
| `role` | string | Required; exactly `ADMIN` or `VIEWER` |

`sub` must not be a display name or a role shared by multiple users.
Different VIEWER users must have different `sub` values.

Proposed test-only identities:

| Subject (`sub`) | Role |
| --- | --- |
| `w8-test-admin-01` | `ADMIN` |
| `w8-test-viewer-a-01` | `VIEWER` |
| `w8-test-viewer-b-01` | `VIEWER` |

These are identity labels, not bearer tokens, passwords, or signing secrets.
Aditya and Diksha must agree on JWT signing, expiration, issuer/audience
verification where configured, and test-only credential provisioning.
W8-01 does not select a signing key or claim that existing Week 6 bearer
tokens are JWTs.

Missing authentication, an invalid or expired token, an invalid signature,
a missing or invalid `sub`, or an unsupported `role` must return HTTP 401.
Do not include raw tokens or credentials in logs, audit records, or errors.

Internal Celery workers continue to process assigned jobs through an internal
service path without requiring an end-user JWT.

## 3. Dataset ownership and job inheritance

- A newly created dataset records the authenticated uploading ADMIN's `sub`
  as its owner identity.
- Dataset ownership is distinct from the user's global role.
- An explicit dataset read grant relates a dataset to a permitted subject.
- An ADMIN has global access to existing datasets and their jobs.
- A VIEWER may read a dataset if their `sub` is its owner or they have an
  explicit read grant. Ownership never overrides the VIEWER action ceiling.
- A job inherits access from its dataset. Resolve the job's parent dataset
  before granting access to job status or rejection results.
- A missing dataset/job and an inaccessible dataset/job produce the same
  not-found response on resource-read endpoints.
- Retrying or recovering a job must not change its dataset ownership or
  permissions.
- Existing datasets without established ownership require an explicit,
  reviewed migration policy; do not silently grant all VIEWERs access.
- Duplicate detection must not reuse a result solely because another
  dataset has the same name or checksum. Reuse must respect the selected
  authorized dataset scope.

## 4. Endpoint permission matrix

| Endpoint | ADMIN | VIEWER | Missing/invalid authentication |
| --- | --- | --- | --- |
| POST `/api/files/upload` | Allowed; a newly created dataset is owned by the uploading ADMIN's `sub` | 403 | 401 |
| GET `/api/v1/ingestions/{job_id}` | Read any existing job | Read only a job in an owned or explicitly permitted dataset; otherwise 404 | 401 |
| GET `/api/v1/ingestions/{job_id}/rejections` | Read any existing job's rejections | Read only a job in an owned or explicitly permitted dataset; otherwise 404 | 401 |
| POST `/api/v1/ingestions/{job_id}/retry` | Allowed for an existing job when its state permits | 403 before job details are returned | 401 |
| POST `/api/v1/ingestions/{job_id}/recover` | Allowed for an existing job when its state permits | 403 before job details are returned | 401 |

The existing upload endpoint does not accept a dataset ID. Upload is
ADMIN-only and must establish the resulting dataset scope safely.

An authenticated ADMIN receives 404 for a nonexistent job. Existing
retry/recovery state conflicts remain 409 after successful authorization.
For read operations, missing and inaccessible jobs must have identical
404 status and response details.

Authentication precedes the action-role decision. A VIEWER receives 403
for ADMIN-only mutations without receiving job details. For status and
rejections, authorize the job before loading or returning job data,
rejection rows, counts, or storage references.

## 5. Shared interfaces and API integration points

`backend/app/auth/authorization_contract.py` defines:

- `Principal`: verified identity passed from the authentication dependency.
- `DatasetScopeReader`: the repository-facing interface Mayur can implement.
- `AuthorizationPort`: the resource-policy interface Diksha can implement.
- `load_job_after_authorization`: an API integration seam that asks the
  policy to authorize access before calling a job-data loader.

The interface accepts mocks and does not import or assume Mayur's final
SQLAlchemy schema. Tests of the mock-based interface are contract evidence,
not proof that the live Week 8 endpoints have been secured.

Required integration order for status and rejection APIs:
1. Validate the JWT and create the principal.
2. Resolve the job's dataset and authorize the principal.
3. Only then load or return job status or rejection information.

Required integration order for retry and recovery APIs:
1. Validate the JWT and create the principal.
2. Enforce the ADMIN action ceiling before disclosing job details.
3. Resolve the job and authorize access.
4. Apply the existing retry/recovery state and worker-lock checks.

Upload must pass the verified principal's `sub` into ownership creation.
Ankush and Mayur must agree on dataset selection and duplicate-lookup
scope before the existing name/checksum reuse path is changed.

## 6. Compatibility and acceptance

Maintain existing CSV, JSON, NDJSON, validation, pagination, storage,
checkpoint, and recovery behavior. End-user authorization must not enter
Celery's record-processing loop.

The integrated application must demonstrate:
- ADMIN can perform allowed operations globally.
- VIEWER A can read a job within their authorized dataset scope.
- VIEWER B receives 404 when attempting to read VIEWER A's unpermitted job.
- VIEWERs receive 403 for upload, retry, and recovery.
- Missing or invalid authentication receives 401.
- Authorized rejection pagination returns the same results and counts.
- Worker checkpoint and duplicate-handling behavior remains correct.

## 7. Review and handover

Mayur reviews ownership persistence, migration of existing datasets,
dataset selection, and the job-to-dataset lookup.
Diksha reviews JWT verification, the principal, denial behavior, and the
shared authorization policy.
Aditya uses the agreed claims and distinct test identities to configure
test-only local and CI credentials.

Open review decisions: JWT verification configuration; treatment of
legacy datasets; precise same-name upload and duplicate-reuse scope.
Record agreed decisions in the parent issue before changing this contract.

Integration ownership transfers to Mayur after the W8-01 handover.
No implementation owner should silently change the agreed contract.
