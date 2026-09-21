
# API Security Implementation

## Purpose

This document describes the API security controls implemented during Week 6 of the CS-45 Scientific Data Ingestion Platform.

The implementation focuses on protecting API endpoints and ensuring that rejection and validation messages returned to clients do not expose sensitive information or unsafe content.

---

## Protected API Operation

The currently implemented protected API operation is:

```text
POST /api/files/upload
````

The endpoint requires authentication and the appropriate role before processing an upload.

### Access Control

| User            | Access             |
| --------------- | ------------------ |
| ADMIN           | Allowed            |
| VIEWER          | `403 Forbidden`    |
| Unauthenticated | `401 Unauthorized` |
| Invalid token   | `401 Unauthorized` |

Authorisation is enforced on the server.

---

## Safe API Error Responses

API error and rejection messages can contain information originating from uploaded files, validation processes, or backend exceptions.

Returning these messages directly to a client can expose information that should remain internal.

A sanitisation service was therefore added to process dynamic rejection messages before they are returned by the API.

The sanitisation service is implemented in:

```text
backend/app/services/safe_messages.py
```

---

## Protected Information

The sanitisation process is designed to prevent the following information from being exposed through API rejection messages:

* Internal Windows file paths
* Internal Unix file paths
* Passwords
* Authentication tokens
* API keys
* Stack-trace information
* HTML/script-like content

---

## Internal Path Protection

Internal Windows and Unix-style paths are removed from dynamic API messages.

Examples of information that should not be exposed include:

```text
C:\internal\application\data\file.csv
```

and:

```text
/app/internal/storage/file.csv
```

These values are replaced with a safe placeholder:

```text
[internal path removed]
```

This prevents clients from learning internal file-system locations.

---

## Credential and Secret Protection

The sanitisation logic identifies common credential patterns.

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

Bearer authentication values are also protected.

Sensitive values are replaced with redacted representations before the message is returned to the client.

---

## Stack Trace Protection

Backend exceptions can contain implementation details such as:

* Python stack traces
* Source file locations
* Internal function names
* Exception information
* Internal paths

These details should not be exposed to API clients.

Stack-trace information is therefore removed from dynamic rejection messages before the response is returned.

---

## HTML and Script Protection

Rejection messages may contain values originating from uploaded or user-controlled data.

HTML special characters are escaped before the message is returned.

This helps ensure that user-controlled values are rendered as text rather than interpreted as executable HTML.

The implementation also removes event-handler style attributes from dynamic content.

Examples of malicious input tested include:

```text
<script>alert('test')</script>
```

and:

```text
<img src=x onerror=alert('test')>
```

The values are sanitised before being returned to the client.

---

## Message Length Limiting

API rejection messages are limited to a maximum display length.

The current maximum is:

```text
500 characters
```

If a message exceeds the limit, it is truncated and an ellipsis is appended.

This prevents extremely large rejection messages from being returned to the client.

---

## Safe Fixed Error Messages

Where the API already has a known error condition, fixed safe messages are preferred.

For example:

```text
No file provided
```

and:

```text
Only CSV files are allowed
```

This avoids unnecessarily exposing internal validation details.

---

## Error Handling

Dynamic error messages from upload validation and processing are passed through the sanitisation service before being returned as API responses.

The implementation covers errors associated with:

* Invalid upload conditions
* Unsupported file types
* Oversized uploads
* CSV parsing failures
* CSV validation failures
* Other dynamic upload rejection messages

---

## Security Principles

The API security implementation follows these principles:

### Do not trust user-controlled input

Uploaded file names, values, and validation information may contain malicious or sensitive content.

### Do not expose internal implementation details

API clients should not receive stack traces, internal paths, or backend implementation information.

### Escape output

User-controlled content should be safely encoded before being displayed.

### Limit response size

Large rejection messages should not be returned without limits.

### Enforce security on the server

API access controls must be enforced by the backend rather than relying on UI restrictions.

---

## Testing

Automated tests were added for safe rejection-message behaviour.

The tests cover:

* Script-like input
* HTML input
* Event-handler attributes
* Internal Windows paths
* Internal Unix paths
* Password values
* Bearer tokens
* API keys
* Stack-trace content
* Long rejection messages
* Empty messages
* Deeply nested JSON-style input

The complete backend test suite currently passes:

```text
75 passed, 1 warning
```

The remaining warning is a Starlette/httpx deprecation warning and does not represent a test failure.

---

## Current Status

### Completed

* Safe rejection-message sanitisation
* HTML escaping
* Script-like content protection
* Event-handler protection
* Internal path removal
* Credential redaction
* Bearer-token redaction
* Stack-trace removal
* Message length limiting
* Automated sanitisation tests

### Pending Integration

Further API security controls will be applied when the remaining backend routes are available:

* Job-scoped access control
* Job ownership checks
* Retry endpoint protection
* Job status protection
* Rejection-result protection
* Final UI security integration


