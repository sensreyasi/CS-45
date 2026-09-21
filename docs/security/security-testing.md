
# Security Testing

## Purpose

This document describes the security tests implemented for Week 6 of the CS-45 Scientific Data Ingestion Platform.

The tests verify authentication, role-based authorisation, protected API access, and safe handling of API rejection messages.

---

## Testing Scope

The Week 6 security testing covers:

1. Authentication
2. Role-based authorisation
3. Protected API endpoint access
4. Safe API error responses
5. Rejection-message sanitisation
6. Malicious input handling

---

## Authentication Tests

### Missing Authentication

A request to the protected upload endpoint without an authentication token must be rejected.

Expected response:

```text
HTTP 401 Unauthorized
````

Expected message:

```text
Authentication required
```

This verifies that protected functionality cannot be accessed anonymously.

---

### Invalid Authentication Token

A request containing an invalid bearer token must be rejected.

Expected response:

```text
HTTP 401 Unauthorized
```

Expected message:

```text
Invalid authentication credentials
```

This verifies that only configured credentials can authenticate successfully.

---

## Role-Based Authorisation Tests

### VIEWER Access to ADMIN Operation

A VIEWER user is authenticated successfully but does not have permission to perform the ADMIN-only upload operation.

Expected response:

```text
HTTP 403 Forbidden
```

Expected message:

```text
Insufficient permissions
```

This verifies that authentication and authorisation are treated as separate security controls.

---

### ADMIN Access

An authenticated ADMIN user is permitted to access the protected upload endpoint.

Existing upload tests use valid ADMIN authentication headers.

This verifies that the role-checking dependency allows authorised users to perform permitted operations.

---

## Safe Rejection Message Tests

The sanitisation tests verify that potentially unsafe or sensitive values are not returned directly to API clients.

---

### Script Input

Script-like input is tested to ensure that it cannot be returned as executable markup.

Example:

```text
<script>alert('test')</script>
```

The sanitisation process escapes unsafe HTML content.

---

### HTML Event Handlers

Event-handler attributes are tested because they can introduce executable browser behaviour.

Example:

```text
<img src=x onerror=alert('test')>
```

The sanitisation process removes event-handler attributes before the content is returned.

---

### Internal File Paths

Windows and Unix-style internal paths are tested.

Examples:

```text
C:\internal\application\data\file.csv
```

and:

```text
/app/internal/storage/file.csv
```

Internal paths are replaced with a safe placeholder.

---

### Passwords and Secrets

Credential patterns are tested to ensure that sensitive values are not returned in clear text.

Examples include:

```text
password=<value>
```

```text
token=<value>
```

```text
api_key=<value>
```

Sensitive values are redacted.

---

### Bearer Tokens

Bearer authentication values are tested to ensure that token values are not exposed through rejection messages.

The token value is replaced with a redacted representation.

---

### Stack Traces

Stack-trace-like content is tested to verify that backend implementation details are not exposed.

The sanitisation process removes stack-trace information from dynamic rejection messages.

---

### Long Messages

Very long rejection messages are tested.

The implementation limits displayed messages to:

```text
500 characters
```

Messages exceeding the limit are truncated safely.

---

### Deeply Nested Input

Deeply nested JSON-style input is included in the security tests to verify that the sanitisation and display policy remains safe when processing complex input values.

---

## Test Organisation

Security-related tests are located in the backend test suite.

Relevant files include:

```text
backend/tests/test_api.py
backend/tests/test_safe_messages.py
backend/tests/test_ingestion_e2e.py
```

The API tests verify authentication and authorisation behaviour.

The safe-message tests verify sanitisation behaviour.

The ingestion end-to-end tests verify that the protected upload functionality continues to work with valid ADMIN authentication.

---

## Test Results

The complete backend test suite currently reports:

```text
75 passed, 1 warning
```

The warning is a Starlette/httpx deprecation warning related to the test client dependency.

It does not represent a failed security test.

---

## Security Test Matrix

| Security Requirement          | Test Coverage      | Status |
| ----------------------------- | ------------------ | ------ |
| Authentication required       | Missing token test | PASS   |
| Invalid credentials rejected  | Invalid token test | PASS   |
| ADMIN authorisation           | ADMIN upload tests | PASS   |
| VIEWER denied ADMIN operation | VIEWER upload test | PASS   |
| Safe HTML handling            | Sanitisation tests | PASS   |
| Script-like input             | Sanitisation tests | PASS   |
| Event-handler input           | Sanitisation tests | PASS   |
| Internal path protection      | Sanitisation tests | PASS   |
| Password protection           | Sanitisation tests | PASS   |
| Token protection              | Sanitisation tests | PASS   |
| API key protection            | Sanitisation tests | PASS   |
| Stack-trace protection        | Sanitisation tests | PASS   |
| Long message protection       | Length-limit test  | PASS   |
| Deeply nested input           | Sanitisation test  | PASS   |

---

## Security Testing Principles

The tests are designed to verify both positive and negative security cases.

### Positive Cases

Authorised users should be able to access operations permitted by their role.

### Negative Cases

Unauthorised users, invalid credentials, and users with insufficient privileges must be rejected.

### Input Safety

Potentially malicious or sensitive values must be safely processed before being returned to clients.

---

## Current Testing Status

### Completed

* Authentication tests
* Invalid credential tests
* Role-based authorisation tests
* ADMIN upload tests
* VIEWER forbidden-access tests
* Safe rejection-message tests
* Malicious input tests
* Credential redaction tests
* Internal path protection tests
* Stack-trace protection tests
* Message length tests
* Deeply nested input tests

### Pending Integration Testing

Additional tests will be required when the remaining backend functionality is implemented:

* Job ownership tests
* Out-of-scope job access tests
* Job status authorisation tests
* Retry authorisation tests
* Rejection-result authorisation tests
* Security audit event tests
* PostgreSQL permission tests
* Browser-level security tests


