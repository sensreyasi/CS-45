# Authentication and RBAC Design

## Purpose

Define the initial authentication and role-based access control (RBAC) design for the CS-45 Scientific Data Ingestion API.

This design provides the security structure for protecting API endpoints as authentication is implemented in future development.

## Authentication Flow

The planned authentication flow is:

```text
Administrator
→ Login
→ Authentication
→ Token or session
→ Protected API
```

Under this planned design, users will authenticate before accessing protected
API functionality.

## Planned Roles

### Administrator

The Administrator role will have access to administrative and protected API functionality, including managing system resources and configuration where required.

### Viewer

A Viewer role may be introduced later for users who only need read-only access to permitted resources.

### System Service

The System Service role is intended for trusted backend services that need to communicate with the API or database.

## Endpoint Authorisation Plan

Authentication and RBAC are not yet enforced in the current MVP. When the
authorisation layer is implemented, the following access rules will apply.

### Protected Administrator Endpoints

- `POST /api/files/upload` — Administrator only
- `POST /api/datasets` — Administrator only when implemented
- `POST /api/jobs/{job_id}/retry` — Administrator only when implemented
- `GET /api/jobs/{job_id}` — Administrator or Viewer when implemented

Access decisions will be enforced by the backend using authenticated identity,
role checks and endpoint permissions. Frontend visibility alone will not be
treated as an authorisation control.

### Public Endpoints

- `GET /health` — No authentication required

## Authorisation

After authentication, the user's role will be checked before allowing access to protected endpoints.

Access should follow the principle of least privilege. Users and services should only receive the permissions required for their responsibilities.

## Protected API Design

The current API does not yet implement complete authentication or RBAC.

Future protected endpoints should:

1. Require a valid authentication token or session.
2. Verify the identity of the requester.
3. Check the user's assigned role.
4. Allow or deny access based on the required permission.
5. Return a safe HTTP response when access is denied.

## Security Considerations

- Authentication credentials must not be hardcoded in source code.
- Secrets and authentication configuration should be stored using environment variables or an appropriate secrets-management solution.
- Tokens or sessions should be handled securely.
- Protected endpoints should enforce authorisation checks.
- Administrative permissions should not be granted to ordinary users unnecessarily.
- Authentication and authorisation failures should return safe error messages without exposing sensitive information.

## Current Status

Authentication and RBAC are documented design requirements and are not
implemented in the current MVP.

The current upload endpoint does not require credentials. For local
development, Docker Compose restricts the backend port to `127.0.0.1`, which
prevents direct access from other machines.

The unauthenticated API must not be exposed publicly. Client demonstrations
should use the local machine or screen sharing until authentication,
authorisation and production network controls are implemented.

Authentication and backend-enforced RBAC remain planned for the next
development phase.
