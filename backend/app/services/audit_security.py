import re
from typing import Any

SENSITIVE_AUDIT_KEY_TERMS = {
    "password",
    "passwd",
    "pwd",
    "token",
    "authorization",
    "api_key",
    "secret",
    "private_key",
    "credential",
    "credentials",
}


def _normalise_audit_key(
    key: object,
) -> str:
    """
    Convert key variants such as clientSecret,
    client-secret and client secret to client_secret.
    """

    key_text = re.sub(
        r"(?<!^)(?=[A-Z])",
        "_",
        str(key).strip(),
    )

    return re.sub(
        r"[^a-zA-Z0-9]+",
        "_",
        key_text,
    ).strip("_").lower()


def _is_sensitive_audit_key(
    key: object,
) -> bool:
    normalised_key = (
        _normalise_audit_key(key)
    )

    return any(
        normalised_key == term
        or normalised_key.startswith(
            f"{term}_"
        )
        or normalised_key.endswith(
            f"_{term}"
        )
        or f"_{term}_" in normalised_key
        for term in SENSITIVE_AUDIT_KEY_TERMS
    )


def sanitise_audit_details(
    details: dict[str, Any] | None,
) -> dict[str, Any]:
    """
    Return audit details containing only safe,
    non-sensitive values and no source-record payloads.
    """

    if details is None:
        return {}

    if not isinstance(details, dict):
        raise TypeError(
            "Audit details must be a dictionary"
        )

    safe_details: dict[str, Any] = {}

    for key, value in details.items():
        normalised_key = _normalise_audit_key(key)

        if normalised_key in {
            "source_record",
            "source_records",
            "record_payload",
            "record_payloads",
        }:
            continue

        if _is_sensitive_audit_key(key):
            continue

        if isinstance(value, dict):
            safe_details[key] = sanitise_audit_details(value)

        elif isinstance(value, list):
            safe_details[key] = [
                (
                    sanitise_audit_details(item)
                    if isinstance(item, dict)
                    else item
                )
                for item in value
            ]

        else:
            safe_details[key] = value

    return safe_details