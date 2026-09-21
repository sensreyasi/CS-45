
# Authentication and RBAC Implementation

## Purpose

This document describes the authentication and role-based access control (RBAC) implemented for Week 6 of the CS-45 Scientific Data Ingestion Platform.

The implementation builds on the existing authentication and RBAC design and provides server-side protection for the API functionality currently implemented in the backend.

---

## Authentication

The backend uses a prototype bearer-token authentication mechanism for local development.

Authentication tokens are configured through environment variables and are not hardcoded in the application source code.

The following environment variables are used:

```env
AUTH_ADMIN_TOKEN=<admin-token>
AUTH_VIEWER_TOKEN=<viewer-token>
````

The authentication flow is:

```text
Client
   |
   | Bearer Token
   v
Authentication
   |
   | Identify User Role
   v
Role-Based Authorisation
   |
   v
Protected API Endpoint
```

A request must provide a valid bearer token before accessing a protected endpoint.

---

## Supported Roles

### ADMIN

The `ADMIN` role is intended for administrative and protected API operations.

For the currently implemented API, an ADMIN user is authorised to upload CSV files.

### VIEWER

The `VIEWER` role is intended for users who require read-only access to authorised resources.

VIEWER users can authenticate successfully but cannot perform ADMIN-only operations such as CSV upload.

Read-only access to job status and rejection results will be protected by the same role-based authorisation model when those endpoints are implemented.

### System Service

The System Service role is intended for trusted backend services that need to communicate with the API or database.

Service-to-service authentication is not part of the currently implemented prototype authentication mechanism.

---

## Authentication Behaviour

The authentication process:

1. Reads the bearer token from the HTTP `Authorization` header.
2. Checks whether the token matches the configured ADMIN token.
3. Checks whether the token matches the configured VIEWER token.
4. Assigns the corresponding role.
5. Rejects missing or invalid credentials.

### Authentication Responses

| Request              | Response                  |
| -------------------- | ------------------------- |
| No bearer token      | `401 Unauthorized`        |
| Invalid bearer token | `401 Unauthorized`        |
| Valid ADMIN token    | Authenticated as `ADMIN`  |
| Valid VIEWER token   | Authenticated as `VIEWER` |

---

## Role-Based Authorisation

Role-based authorisation is implemented using a reusable role-checking dependency.

Protected endpoints specify the role required to access the operation.

The current implementation uses server-side role enforcement.

### Current Role Permissions

| Role           | Permission                                              |
| -------------- | ------------------------------------------------------- |
| ADMIN          | Authorised to upload CSV files                          |
| VIEWER         | Authenticated but restricted from ADMIN-only operations |
| System Service | Reserved for future service-to-service access           |

Future read-only endpoints will apply the appropriate role and resource-access checks.

---

## Protected Endpoint

The currently implemented protected endpoint is:

```text
POST /api/files/upload
```

The endpoint requires:

```text
Authorization: Bearer <token>
```

### Access Control

| User            | Upload Endpoint    |
| --------------- | ------------------ |
| ADMIN           | Allowed            |
| VIEWER          | `403 Forbidden`    |
| Unauthenticated | `401 Unauthorized` |
| Invalid token   | `401 Unauthorized` |

---

## Server-Side Enforcement

Authorisation is enforced by the backend.

The implementation does not rely on hiding buttons or UI elements to provide security.

A user cannot bypass the role requirement by directly sending a request to the API.

The backend checks the authenticated user's role before allowing the protected operation to execute.

---

## Least Privilege

The implementation follows the principle of least privilege.

ADMIN permissions are restricted to users that require administrative functionality.

VIEWER users do not receive ADMIN permissions.

Future endpoints should define their required role explicitly and should only grant the minimum permissions required for the operation.

---

## Secure Configuration

Authentication credentials are provided through environment variables.

Example:

```env
AUTH_ADMIN_TOKEN=<admin-token>
AUTH_VIEWER_TOKEN=<viewer-token>
```

The local `.env` file is not committed to the repository.

Real authentication credentials must not be included in source code, documentation, test files, or Git history.

---

## Security Error Responses

Authentication and authorisation failures use safe messages.

Examples include:

```text
Authentication required
```

```text
Invalid authentication credentials
```

```text
Insufficient permissions
```

The responses do not expose authentication credentials, internal implementation details, stack traces, or file-system paths.

---

## Testing

Authentication and RBAC behaviour is covered by automated tests.

The tests verify:

* Requests without authentication are rejected.
* Invalid authentication tokens are rejected.
* VIEWER users cannot access the ADMIN-only upload operation.
* ADMIN users can access the protected upload operation when valid credentials are supplied.

The complete backend test suite currently passes:

```text
75 passed, 1 warning
```

The remaining warning is a Starlette/httpx deprecation warning and does not represent a test failure.

---

## Current Status

### Completed

* Prototype bearer-token authentication
* ADMIN role
* VIEWER role
* Server-side role checking
* Protected CSV upload endpoint
* Authentication failure handling
* Authorisation failure handling
* Authentication and RBAC security tests
* Environment-based authentication configuration

### Pending Integration

The following security controls require the corresponding backend functionality:

* Job ownership
* Job-scoped authorisation
* Job status endpoint protection
* Retry endpoint protection
* Rejection-result endpoint protection
* Security audit event integration
* System Service authentication



