# CS-45 Week 4 Security Assessment

## 1. Security Architecture

![CS-45 Security Architecture](security-architecture.png)
This document records the initial security architecture, trust boundaries,
STRIDE analysis, threat register, and security requirements for the CS-45
scientific data ingestion prototype.

The current prototype flow is:

User / Admin
→ Frontend
→ FastAPI
→ File Upload Security
→ CSV Processing
→ Validation
→ Accepted / Rejected Records
→ PostgreSQL

The purpose of this security assessment is to identify security risks early
and define controls that can be implemented by the relevant development teams.


## 2. Trust Boundaries

![CS-45 Trust Boundaries](trust-boundaries.png)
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
| TR-001 | FastAPI | Unauthenticated API access | Medium | High | High | Authentication / protected endpoints | Planned |
| TR-002 | File Upload | Malicious file disguised as CSV | High | High | High | Extension and content validation | In Progress |
| TR-003 | Filename | Path traversal | Medium | High | High | Filename sanitisation | In Progress |
| TR-004 | Uploaded File | File modification | Medium | Medium | Medium | SHA-256 checksum | Planned |
| TR-005 | PostgreSQL | SQL injection | Medium | High | High | ORM / parameterised queries | In Progress |
| TR-006 | Admin Actions | User denies an action | Medium | Medium | Medium | Audit logging | Planned |
| TR-007 | GitHub / Config | Credential exposure | Medium | High | High | .env / .gitignore | In Progress |
| TR-008 | FastAPI | Sensitive stack trace | Medium | Medium | Medium | Safe error handling | Planned |
| TR-009 | PostgreSQL | Unnecessary public exposure | Low | High | Medium | Restricted DB access | Planned |
| TR-010 | Upload API | Oversized upload DoS | High | High | High | Configurable file-size limit | In Progress |
| TR-011 | CSV Parser | Malformed file causes failure | Medium | Medium | Medium | Content validation and error handling | In Progress |
| TR-012 | API | Excessive repeated requests | Medium | Medium | Medium | Rate limiting later | Backlog |
| TR-013 | API Roles | User gains admin privilege | Medium | High | High | Backend RBAC | Planned |
| TR-014 | PostgreSQL | Over-privileged DB account | Medium | High | High | Least-privilege DB role | Planned |
| TR-015 | Validation | Invalid data stored as accepted | Medium | High | High | Validation and QA testing | In Progress |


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

### SEC-005 — Configurable Upload Size Limit
The upload endpoint must enforce a configurable maximum file size for the prototype.

**Related threats:** TR-010

**Acceptance criteria:**
- Oversized files are rejected.
- Rejection does not crash the backend.
- Maximum size can be changed through configuration.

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


## 6. Jira Security Findings

The following security findings were converted into Jira tasks for implementation and tracking.

| Jira ID | Security Finding | Related Threats | Related Requirements | Owner |
|---|---|---|---|---|
| SEC-01 | Secure file type validation | TR-002, TR-011 | SEC-002, SEC-003 | Ankush |
| SEC-02 | Safe filename handling | TR-003 | SEC-004 | Ankush |
| SEC-03 | Protect application and database secrets | TR-007 | SEC-006 | Diksha / Mayur |
| SEC-04 | Secure PostgreSQL access and queries | TR-005, TR-009, TR-014 | SEC-007, SEC-008 | Mayur / Diksha |
| SEC-05 | Configurable upload size limit | TR-010 | SEC-005 | Ankush / Sreyasi |
| SEC-06 | Authentication and RBAC architecture | TR-001, TR-013 | SEC-011 | Diksha |

