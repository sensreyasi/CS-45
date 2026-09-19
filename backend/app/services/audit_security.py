from typing import Any


SENSITIVE_AUDIT_KEYS = {
    "password",
    "passwd",
    "pwd",
    "token",
    "access_token",
    "authorization",
    "api_key",
    "secret",
}


def sanitise_audit_details(
    details: dict[str, Any] | None,
) -> dict[str, Any]:
    """Return audit details containing only safe, non-sensitive values."""

    if details is None:
        return {}

    if not isinstance(details, dict):
        raise ValueError("Audit details must be a dictionary")

    safe_details: dict[str, Any] = {}

    for key, value in details.items():
        normalised_key = str(key).strip().lower().replace("-", "_")

        if normalised_key in SENSITIVE_AUDIT_KEYS:
            continue

        if isinstance(value, dict):
            safe_details[key] = sanitise_audit_details(value)
        elif isinstance(value, list):
            safe_details[key] = [
                sanitise_audit_details(item)
                if isinstance(item, dict)
                else item
                for item in value
            ]
        else:
            safe_details[key] = value

    return safe_details