"""Stable safe reason codes for Week 10 typed validation."""

from typing import Literal, cast

TypedReasonCode = Literal[
    "REQUIRED_FIELD",
    "INVALID_INTEGER",
    "INVALID_DECIMAL",
    "INVALID_DATE",
    "INVALID_BOOLEAN",
    "VALUE_OUT_OF_RANGE",
    "VALUE_NOT_ALLOWED",
    "UNMAPPED_REQUIRED_FIELD",
    "TARGET_CONSTRAINT_FAILED",
]


SAFE_TYPED_REASON_CODES: frozenset[str] = frozenset(
    {
        "REQUIRED_FIELD",
        "INVALID_INTEGER",
        "INVALID_DECIMAL",
        "INVALID_DATE",
        "INVALID_BOOLEAN",
        "VALUE_OUT_OF_RANGE",
        "VALUE_NOT_ALLOWED",
        "UNMAPPED_REQUIRED_FIELD",
        "TARGET_CONSTRAINT_FAILED",
    }
)


def require_typed_reason_code(
    reason_code: str,
) -> TypedReasonCode:
    """Reject non-catalogued or internal reason codes."""

    if reason_code not in SAFE_TYPED_REASON_CODES:
        raise ValueError(
            "Unsupported typed validation reason code"
        )

    return cast(
        TypedReasonCode,
        reason_code,
    )
