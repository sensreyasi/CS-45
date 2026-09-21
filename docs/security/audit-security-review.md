# Audit Security Review � Week 6

## Purpose

This document defines the security requirements for audit events in the Scientific Data Ingestion Platform. It complements the audit-event persistence implemented by the database/integration work.

## Required Audit Information

Security-relevant operations should be traceable through audit events. An audit event should capture:

- Actor -  the authenticated user performing the action.
- Action - the security-relevant operation performed.
- Job - the affected ingestion job, where applicable.
- Timestamp - when the event occurred.

## Sensitive Information That Must Not Be Audited

Audit events must not contain:

- Authentication or bearer tokens.
- Passwords.
- Raw `Authorization` headers.
- Application secrets or API keys.
- Full uploaded records or complete confidential file contents.
- Internal implementation details that are not required for security traceability.

Audit details should contain only the minimum information necessary to explain the security-relevant action.

## Audit Event Protection

The audit layer should:

1. Preserve the actor, action, job identifier and timestamp required for traceability.
2. Avoid storing credentials or authentication material.
3. Avoid storing complete uploaded records or confidential dataset contents.
4. Validate audit input before persistence.
5. Use bounded fields to prevent unnecessarily large audit entries.
6. Preserve audit-event integrity when database operations fail.
7. Follow least-privilege database access.

## Security Testing

Security tests should verify that:

- Audit events contain the required traceability fields.
- Tokens and authentication headers are not stored in audit details.
- Passwords and secrets are not stored in audit details.
- Full record contents are not stored in audit details.
- Invalid audit input is rejected.
- Audit events remain associated with the relevant job where applicable.
- Audit failures do not leave partially committed database changes.

## Integration Boundary

The durable audit-event persistence is implemented by the database/integration component. This security review defines the security expectations that must be verified when the audit service is integrated with the protected API and job/rejection operations.

The security layer must ensure that audit calls receive only the minimum information required for traceability.

## Review Status

- Authentication and role-based authorisation: implemented on the security branch.
- Safe API error handling: implemented and tested.
- Safe rejection-message sanitisation: implemented and tested.
- Durable audit-event persistence: implemented on the database/integration branch and pending integration.
- Sensitive-data audit testing: to be executed against the integrated audit service.
- Database least-privilege review: to be verified during integration.
