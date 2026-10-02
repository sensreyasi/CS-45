import pytest
from fastapi import HTTPException

from app.auth.authorization_contract import Principal
from app.auth.schema_configuration_policy import (
    require_admin,
    require_schema_configuration_read,
)


def principal(subject, role):
    return Principal.from_verified_claims(
        {
            "sub": subject,
            "role": role,
        }
    )


def test_admin_can_perform_schema_configuration_mutation():
    require_admin(
        principal("w9-admin-01", "ADMIN")
    )


def test_viewer_cannot_perform_schema_configuration_mutation():
    with pytest.raises(HTTPException) as failure:
        require_admin(
            principal("w9-viewer-01", "VIEWER")
        )

    assert failure.value.status_code == 403
    assert failure.value.detail == "Insufficient permissions"


@pytest.mark.parametrize(
    "role",
    ["ADMIN", "VIEWER"],
)
def test_authenticated_roles_can_read_schema_configuration(role):
    require_schema_configuration_read(
        principal(
            f"w9-{role.lower()}-01",
            role,
        )
    )


def test_invalid_role_cannot_read_schema_configuration():
    with pytest.raises(ValueError):
        Principal.from_verified_claims(
            {
                "sub": "w9-invalid-01",
                "role": "INVALID",
            }
        )
