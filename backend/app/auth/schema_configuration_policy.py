"""Week 9 schema configuration authorization policy."""

from fastapi import HTTPException

from app.auth.authorization_contract import Principal


def require_admin(principal: Principal) -> None:
    """Require ADMIN role for schema configuration mutations."""

    if principal.role != "ADMIN":
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions",
        )


def require_schema_configuration_read(
    principal: Principal,
) -> None:
    """Allow authenticated ADMIN and VIEWER principals to read."""

    if principal.role not in ("ADMIN", "VIEWER"):
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions",
        )