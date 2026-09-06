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

To be completed as part of the next security activity.


## 6. Jira Security Findings

Security findings from this assessment will be converted into Jira tickets
and assigned to the relevant development owners.
