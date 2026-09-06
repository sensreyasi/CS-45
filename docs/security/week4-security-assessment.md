# CS-45 Week 4 Security Assessment

> Initial assessment prepared in Week 4. Implementation status reviewed on
> 6 September 2026 against `integration/mvp`.

## 1. Security Architecture

![CS-45 Security Architecture](security-architecture.png)

> **Figure status:** This is the initial Week 4 target architecture. In the
> current MVP, Swagger or curl connects directly to FastAPI and the React
> frontend remains planned. The implemented upload route is
> `POST /api/files/upload`. Authentication and formal database least privilege
> remain outstanding.

This document records the initial security architecture, trust boundaries,
STRIDE analysis, threat register, and security requirements for the CS-45
scientific data ingestion prototype.

The current backend MVP flow is:

```text
User / Administrator
→ API client (Swagger or curl)
→ FastAPI
→ File upload security
→ CSV processing
→ Record validation
→ Accepted and rejected records
→ PostgreSQL
```

A browser-based demonstration UI is planned as the next MVP activity.

The purpose of this security assessment is to identify security risks early
and define controls that can be implemented by the relevant development teams.


## 2. Trust Boundaries

![CS-45 Trust Boundaries](trust-boundaries.png)

> **Figure status:** This is the initial Week 4 trust-boundary model. The
> frontend remains planned, and current local clients connect directly to
> FastAPI. The implemented upload route is `POST /api/files/upload`. The
> least-privilege database control shown here is required but is not currently
> met because `app_user` is a PostgreSQL superuser.

### TB-01: External User → Application

The external user is considered untrusted. HTTP requests, uploaded files,
metadata and future authentication tokens cross this boundary.

Main risks:
- Spoofing
- Malicious input
- Oversized uploads
- Unauthorised API access

Main controls:
- Authentication
- Input validation
- Upload size restrictions
- Backend authorisation


### TB-02: Application / API → File Processing

Uploaded file content must remain untrusted until security checks are complete.

Main risks:
- Malicious file
- Path traversal
- Binary file renamed as CSV
- Malformed input
- Resource exhaustion

Main controls:
- Extension validation
- MIME/content validation
- Filename sanitisation
- Server-generated filenames
- Configurable file-size limits


### TB-03: Application → PostgreSQL

PostgreSQL is a protected application resource.

Main risks:
- SQL injection
- Credential exposure
- Excessive database privileges
- Unauthorised data modification

Main controls:
- SQLAlchemy / parameterised queries
- Least-privilege database account
- Environment variables for credentials
- Restricted database network access


## 3. STRIDE Analysis

| ID | STRIDE Category | Component | Threat | Initial Control |
|---|---|---|---|---|
| S-01 | Spoofing | FastAPI | Unauthorised user accesses ingestion API | Authentication and RBAC |
| T-01 | Tampering | File Upload | Malicious or modified CSV | File checks and SHA-256 |
| T-02 | Tampering | Filename | Path traversal through filename | Sanitisation and UUID filename |
| T-03 | Tampering | PostgreSQL | SQL injection | ORM / parameterised queries |
| R-01 | Repudiation | Admin Actions | User denies performing an action | Audit logging |
| I-01 | Information Disclosure | GitHub / Config | Credentials exposed in repository | .env and .gitignore |
| I-02 | Information Disclosure | API | Stack trace exposes internal information | Safe error handling |
| D-01 | Denial of Service | Upload API | Oversized upload exhausts resources | Upload-size restriction |
| D-02 | Denial of Service | CSV Parser | Malformed file crashes parser | Safe parsing and error handling |
| E-01 | Elevation of Privilege | API | Normal user performs admin action | Backend RBAC |
| E-02 | Elevation of Privilege | PostgreSQL | Application account has excessive rights | Least privilege |


## 4. Threat Register

| ID | Asset / Component | Threat | Likelihood | Impact | Risk | Proposed Control | Status |
|---|---|---|---|---|---|---|---|
| TR-001 | FastAPI | Unauthenticated API access | Medium | High | High | Authentication and protected endpoints | Deferred |
| TR-002 | File upload | Malicious file disguised as CSV | High | High | High | Extension and content validation | Implemented and verified |
| TR-003 | Filename | Path traversal | Medium | High | High | Filename sanitisation and randomized filename | Implemented and verified |
| TR-004 | Uploaded file | File modification | Medium | Medium | Medium | SHA-256 checksum | Implemented and verified |
| TR-005 | PostgreSQL | SQL injection | Medium | High | High | ORM and parameterised queries | Implemented and verified |
| TR-006 | Administrative actions | User denies an action | Medium | Medium | Medium | Audit logging | Partially implemented |
| TR-007 | GitHub and configuration | Credential exposure | Medium | High | High | `.env`, `.gitignore` and required secrets | Implemented and verified |
| TR-008 | FastAPI | Sensitive stack trace | Medium | Medium | Medium | Controlled error handling | Partially implemented |
| TR-009 | PostgreSQL | Unnecessary public exposure | Low | High | Medium | Restricted database access | Mitigated for local MVP |
| TR-010 | Upload API | Oversized upload denial of service | High | High | High | 10 MiB upload limit | Implemented and verified |
| TR-011 | CSV parser | Malformed file causes failure | Medium | Medium | Medium | Content validation and controlled errors | Implemented and verified |
| TR-012 | API | Excessive repeated requests | Medium | Medium | Medium | Rate limiting | Backlog |
| TR-013 | API roles | User gains administrator privilege | Medium | High | High | Backend RBAC | Deferred |
| TR-014 | PostgreSQL | Over-privileged database account | Medium | High | High | Least-privilege database role | Open - superuser role confirmed |
| TR-015 | Validation | Invalid data stored as accepted | Medium | High | High | Validation and QA testing | Implemented and verified |


## 5. Security Requirements

The following initial security requirements are derived from the Week 4 STRIDE analysis and threat register.

### SEC-001 — API Input Validation
All externally supplied API input must be validated before processing.

**Related threats:** TR-001, TR-015

**Acceptance criteria:**
- Invalid API input returns a controlled 4xx response.
- Unexpected values do not crash the application.
- Input validation is enforced on the backend.

---

### SEC-002 — Restrict Initial Upload Type
During the current prototype sprint, only CSV files shall be accepted by the upload endpoint.

**Related threats:** TR-002

**Acceptance criteria:**
- `.csv` files are accepted.
- `.exe`, `.py`, `.zip`, and other unsupported formats are rejected.
- Rejection returns a clear controlled response.

---

### SEC-003 — Validate File Content
The system must not rely only on the file extension. Uploaded file content should be checked before parsing.

**Related threats:** TR-002, TR-011

**Acceptance criteria:**
- Binary files renamed as `.csv` are rejected.
- Empty files are rejected.
- Missing or malformed headers are handled safely.

---

### SEC-004 — Filename Sanitisation
User-supplied filenames must not directly determine server filesystem paths.

**Related threats:** TR-003

**Acceptance criteria:**
- Path traversal strings such as `../../../` are not used directly.
- Filenames are sanitised.
- Server-generated filenames or UUIDs are used where appropriate.

---

### SEC-005 — Upload Size Limit

The upload endpoint must enforce a maximum file size. The current MVP limit is
10 MiB.

**Related threats:** TR-010

**Acceptance criteria:**

- Files larger than 10 MiB are rejected with HTTP 413.
- Rejection does not crash the backend.
- Files within the limit continue to security and CSV validation.

External configuration of the size limit is deferred to a future deployment
configuration.

---

### SEC-006 — Protect Secrets
Database credentials, API keys, and other secrets must not be hard-coded in source code.

**Related threats:** TR-007

**Acceptance criteria:**
- Local secrets are stored in `.env`.
- `.env` is included in `.gitignore`.
- `.env.example` contains placeholders only.
- No real secrets are committed to GitHub.

---

### SEC-007 — Safe Database Queries
Database queries must use SQLAlchemy ORM or parameterised queries.

**Related threats:** TR-005

**Acceptance criteria:**
- User input is not directly concatenated into SQL statements.
- Database operations use ORM or parameterised queries.

---

### SEC-008 — Least-Privilege Database Access
The application database account should only have the privileges required by the prototype.

**Related threats:** TR-009, TR-014

**Acceptance criteria:**
- The application does not use an unnecessarily privileged database account.
- PostgreSQL is not exposed publicly unless explicitly required.
- Database access is restricted to required services.

**Current MVP status: Not met.**

Runtime verification on 6 September 2026 confirmed that `app_user` currently
has PostgreSQL superuser, database-creation and role-creation privileges. This
is tolerated only for the isolated local prototype and must be replaced with a
restricted application role before shared or production deployment.

---

### SEC-009 — Safe Error Handling
The API must not expose internal stack traces, credentials, database connection details, or local file paths to users.

**Related threats:** TR-008

**Acceptance criteria:**
- Users receive controlled error messages.
- Sensitive internal details remain in server logs only.

---

### SEC-010 — Data Integrity Check
Uploaded files should support integrity verification using a cryptographic checksum such as SHA-256.

**Related threats:** TR-004

**Acceptance criteria:**
- A checksum can be generated for uploaded files.
- Checksum metadata can be stored with file information.

---

### SEC-011 — Authentication for Administrative Functions
Administrative endpoints should require authenticated access in the future secured prototype.

**Related threats:** TR-001, TR-013

**Acceptance criteria:**
- Authentication design is documented.
- Administrative operations are identified as protected operations.
- Backend authorisation is planned rather than relying on frontend controls only.

---

### SEC-012 — Audit Security-Relevant Actions
Important administrator and ingestion actions should be auditable.

**Related threats:** TR-006

**Acceptance criteria:**
- Security-relevant events identify the action performed.
- Where authentication exists, the acting user is recorded.
- Event timestamps and results are recorded.

---

### SEC-013 — Invalid Records Must Not Enter Accepted Results
Records that fail configured validation rules must not be stored as accepted records.

**Related threats:** TR-015

**Acceptance criteria:**
- Failed rows are separated from accepted rows.
- Rejected rows include an explainable rejection reason.
- Accepted and rejected counts are testable.

---

### SEC-014 — Malformed Files Must Fail Safely
Malformed CSV files must not crash the ingestion service.

**Related threats:** TR-011

**Acceptance criteria:**
- Parser errors are caught.
- The API returns a controlled failure response.
- The application remains available after malformed input.


## 6. Security Finding Status

The following findings originated from the Week 4 security assessment. The
identifiers below are assessment tracking identifiers and may not match Git
commit prefixes or the final Jira issue keys.

| Finding ID | Security finding | Related requirements | Owner | MVP status |
|---|---|---|---|---|
| SEC-01 | Secure file type and content validation | SEC-002, SEC-003 | Ankush | Implemented and verified |
| SEC-02 | Safe filename handling | SEC-004 | Ankush | Implemented and verified |
| SEC-03 | Protect application and database secrets | SEC-006 | Diksha / Mayur | Implemented for local MVP |
| SEC-04 | Secure PostgreSQL access and queries | SEC-007, SEC-008 | Mayur / Diksha | Partially implemented |
| SEC-05 | Upload size limit | SEC-005 | Ankush / Sreyasi | Implemented as a fixed 10 MiB limit |
| SEC-06 | Authentication and RBAC architecture | SEC-011 | Diksha | Design documented; implementation deferred |

### Implementation Evidence

- File extension, content type, binary-content, UTF-8, header and size checks
  are implemented in `backend/app/services/file_security.py`.
- Security unit and API tests verify the upload controls.
- Uploaded filenames are sanitised and prefixed with a randomized identifier.
- SHA-256 checksums are stored with file metadata.
- SQLAlchemy is used for database access.
- PostgreSQL and FastAPI host ports are restricted to `127.0.0.1`.
- Real secrets remain in the ignored `.env` file.
- The complete automated suite currently passes 59 tests.


### Partially Implemented Finding

SEC-04 is partially implemented because SQLAlchemy query safety and
localhost-only database exposure are in place. However, runtime verification
confirmed that `app_user` is currently a PostgreSQL superuser. Creating and
verifying a restricted application role remains mandatory before any shared
or production deployment.

## 7. Remaining Security Work

The following controls are intentionally outside the current local MVP:

- Authentication and role-based access control
- Formal PostgreSQL least-privilege grants
- Rate limiting
- User-attributed audit logging
- Deployment secret management
- TLS and reverse-proxy hardening
- Public network and firewall configuration
- External configuration of the upload-size limit
- Security monitoring and alerting

## 8. Current Security Position

The implemented controls are suitable for a local pre-client MVP
demonstration. The application must not yet be described as publicly
deployable or production-ready because authentication, TLS, production
network controls and formal database privilege restrictions remain pending.
