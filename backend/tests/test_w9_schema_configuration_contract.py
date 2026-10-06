"""Contract tests for W9-SRE-01 schema configuration interfaces."""

import inspect
from datetime import datetime, timezone
from unittest.mock import Mock, patch
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.schema_configurations_contract import (
    get_schema_configuration_reader,
    get_schema_configuration_validator,
    get_schema_configuration_writer,
    get_schema_contract_principal,
    router,
)
from app.auth.authorization_contract import Principal
from app.database.connection import get_db
from app.schemas import schema_configuration as schema_models
from app.schemas.schema_configuration import (
    CreateSchemaConfigurationRequest,
    CreateSchemaConfigurationVersionRequest,
    SchemaConfiguration,
    SchemaConfigurationVersion,
    UploadSchemaSelectionRequest,
    ValidateSchemaSampleResponse,
)
from app.services.schema_configuration_audit_service import (
    SCHEMA_CONFIGURATION_ACTIVATED,
    SCHEMA_CONFIGURATION_CREATED,
    SCHEMA_CONFIGURATION_DEACTIVATED,
    SCHEMA_CONFIGURATION_SAMPLE_VALIDATED,
    SCHEMA_CONFIGURATION_VERSION_CREATED,
)

CONFIGURATION_ID = UUID(
    "11111111-1111-1111-1111-111111111111"
)
VERSION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)
CREATED_AT = datetime(
    2026,
    9,
    28,
    0,
    0,
    tzinfo=timezone.utc,
)


def valid_tsv_payload() -> dict:
    return {
        "name": "clinical-sample-schema",
        "description": (
            "Configuration for clinical sample ingestion"
        ),
        "format": "TSV",
        "delimiter": "\t",
        "has_header": True,
        "encoding": "utf-8",
        "fields": [
            {
                "source_name": "sample_id",
                "target_name": "sample_id",
                "data_type": "string",
                "required": True,
                "nullable": False,
            },
            {
                "source_name": "age",
                "target_name": "patient_age",
                "data_type": "integer",
                "required": True,
                "nullable": False,
            },
        ],
        "validation_rules": [],
        "transformations": [],
    }


def version_payload() -> dict:
    payload = valid_tsv_payload()
    payload.pop("name")
    return payload


def configuration_resource() -> SchemaConfiguration:
    return SchemaConfiguration(
        id=CONFIGURATION_ID,
        name="clinical-sample-schema",
        description="Clinical sample schema",
        active_version_id=VERSION_ID,
        is_active=True,
        created_by="w9-admin-01",
        created_at=CREATED_AT,
    )


def version_resource() -> SchemaConfigurationVersion:
    return SchemaConfigurationVersion(
        id=VERSION_ID,
        configuration_id=CONFIGURATION_ID,
        version=1,
        is_active=True,
        created_by="w9-admin-01",
        created_at=CREATED_AT,
        format="TSV",
        delimiter="\t",
        has_header=True,
        encoding="utf-8",
        fields=[
            {
                "source_name": "sample_id",
                "target_name": "sample_id",
                "data_type": "string",
                "required": True,
                "nullable": False,
            }
        ],
        validation_rules=[],
        transformations=[],
    )


class FakeReader:
    def __init__(
        self,
        configuration: SchemaConfiguration | None = None,
    ) -> None:
        self.configuration = configuration

    def list_accessible_configurations(
        self,
        principal_sub: str,
    ) -> list[SchemaConfiguration]:
        if self.configuration is None:
            return []
        return [self.configuration]

    def get_configuration(
        self,
        principal_sub: str,
        configuration_id: UUID,
    ) -> SchemaConfiguration | None:
        return self.configuration

    def get_configuration_version(
        self,
        configuration_version_id: UUID,
    ) -> SchemaConfigurationVersion | None:
        if configuration_version_id == VERSION_ID:
            return version_resource()
        return None


class FakeWriter:
    def create_configuration(
        self,
        principal_sub: str,
        request: CreateSchemaConfigurationRequest,
    ) -> SchemaConfiguration:
        return SchemaConfiguration(
            id=CONFIGURATION_ID,
            name=request.name,
            description=request.description,
            active_version_id=VERSION_ID,
            is_active=True,
            created_by=principal_sub,
            created_at=CREATED_AT,
        )

    def create_version(
        self,
        principal_sub: str,
        configuration_id: UUID,
        request: CreateSchemaConfigurationVersionRequest,
    ) -> SchemaConfigurationVersion:
        return SchemaConfigurationVersion(
            id=VERSION_ID,
            configuration_id=configuration_id,
            version=2,
            is_active=True,
            created_by=principal_sub,
            created_at=CREATED_AT,
            **request.model_dump(),
        )

    def set_configuration_active(
        self,
        principal_sub: str,
        configuration_id: UUID,
        *,
        is_active: bool,
    ) -> SchemaConfiguration:
        return SchemaConfiguration(
            id=configuration_id,
            name="clinical-sample-schema",
            description=(
                "Configuration for clinical sample ingestion"
            ),
            active_version_id=VERSION_ID,
            is_active=is_active,
            created_by=principal_sub,
            created_at=CREATED_AT,
        )


class FakeValidator:
    def validate_sample(
        self,
        principal_sub: str,
        configuration_id: UUID,
        request,
    ) -> ValidateSchemaSampleResponse:
        return ValidateSchemaSampleResponse(
            valid=True,
            accepted_records=len(request.records),
            rejected_records=0,
            errors=[],
        )


def contract_client(
    *,
    principal: Principal | None,
    reader: FakeReader | None = None,
) -> TestClient:
    app = FastAPI()
    app.include_router(router)

    app.dependency_overrides[
        get_db
    ] = lambda: Mock()

    app.dependency_overrides[
        get_schema_configuration_reader
    ] = lambda: (
        reader
        if reader is not None
        else FakeReader(configuration_resource())
    )
    app.dependency_overrides[
        get_schema_configuration_writer
    ] = FakeWriter
    app.dependency_overrides[
        get_schema_configuration_validator
    ] = FakeValidator

    if principal is not None:
        app.dependency_overrides[
            get_schema_contract_principal
        ] = lambda: principal

    return TestClient(app)


def test_valid_tsv_configuration_is_accepted():
    request = CreateSchemaConfigurationRequest(
        **valid_tsv_payload()
    )

    assert request.format == "TSV"
    assert request.delimiter == "\t"
    assert request.fields[1].target_name == "patient_age"


def test_tsv_requires_single_tab_delimiter():
    payload = valid_tsv_payload()
    payload["delimiter"] = ","

    with pytest.raises(
        ValidationError,
        match="single tab character",
    ):
        CreateSchemaConfigurationRequest(
            **payload
        )


def test_unsupported_source_format_is_rejected():
    payload = valid_tsv_payload()
    payload["format"] = "XML"

    with pytest.raises(ValidationError):
        CreateSchemaConfigurationRequest(
            **payload
        )


def test_unsupported_data_type_is_rejected():
    payload = valid_tsv_payload()
    payload["fields"][0]["data_type"] = "date"

    with pytest.raises(ValidationError):
        CreateSchemaConfigurationRequest(
            **payload
        )


@pytest.mark.parametrize(
    ("field_key", "duplicate_value"),
    [
        ("source_name", "sample_id"),
        ("target_name", "sample_id"),
    ],
)
def test_duplicate_field_names_are_rejected(
    field_key,
    duplicate_value,
):
    payload = valid_tsv_payload()
    payload["fields"][1][field_key] = duplicate_value

    with pytest.raises(
        ValidationError,
        match="duplicate",
    ):
        CreateSchemaConfigurationRequest(
            **payload
        )


def test_required_field_cannot_be_nullable():
    payload = valid_tsv_payload()
    payload["fields"][0]["nullable"] = True

    with pytest.raises(
        ValidationError,
        match="required field cannot be nullable",
    ):
        CreateSchemaConfigurationRequest(
            **payload
        )


def test_configuration_version_is_immutable():
    version = version_resource()

    with pytest.raises(
        ValidationError,
        match="frozen",
    ):
        version.version = 2


def test_viewer_cannot_create_or_version_configuration():
    client = contract_client(
        principal=Principal(
            sub="w9-viewer-01",
            role="VIEWER",
        )
    )

    create_response = client.post(
        "/api/v1/schema-configurations",
        json=valid_tsv_payload(),
    )
    version_response = client.post(
        (
            "/api/v1/schema-configurations/"
            f"{CONFIGURATION_ID}/versions"
        ),
        json=version_payload(),
    )

    assert create_response.status_code == 403
    assert version_response.status_code == 403

def test_viewer_cannot_validate_schema_sample():
    client = contract_client(
        principal=Principal(
            sub="w9-viewer-01",
            role="VIEWER",
        )
    )

    response = client.post(
        (
            "/api/v1/schema-configurations/"
            f"{CONFIGURATION_ID}/validate-sample"
        ),
        json={"records": [{"sample_id": "sample-001"}]},
    )

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Insufficient permissions"
    }


def test_missing_or_inaccessible_configuration_returns_404():
    client = contract_client(
        principal=Principal(
            sub="w9-viewer-01",
            role="VIEWER",
        ),
        reader=FakeReader(None),
    )

    response = client.get(
        "/api/v1/schema-configurations/"
        f"{CONFIGURATION_ID}"
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Schema configuration not found"
    }


def test_missing_authentication_returns_401():
    client = contract_client(
        principal=None,
    )

    response = client.get(
        "/api/v1/schema-configurations"
    )

    assert response.status_code == 401


def test_upload_selection_accepts_version_id_and_legacy_empty_request():
    selected = UploadSchemaSelectionRequest(
        schema_configuration_version_id=VERSION_ID
    )
    legacy = UploadSchemaSelectionRequest()

    assert (
        selected.schema_configuration_version_id
        == VERSION_ID
    )
    assert (
        legacy.schema_configuration_version_id
        is None
    )


def test_contract_models_do_not_depend_on_sqlalchemy():
    source = inspect.getsource(
        schema_models
    )

    import_lines = [
        line.strip().lower()
        for line in source.splitlines()
        if line.strip().startswith(
            ("import ", "from ")
        )
    ]

    assert all(
        "sqlalchemy" not in line
        for line in import_lines
    )


def test_contract_does_not_store_credentials():
    models = [
        CreateSchemaConfigurationRequest,
        SchemaConfiguration,
        SchemaConfigurationVersion,
        UploadSchemaSelectionRequest,
    ]

    forbidden_fragments = {
        "token",
        "password",
        "secret",
        "credential",
    }

    for model in models:
        field_names = {
            field_name.lower()
            for field_name
            in model.model_fields
        }

        assert all(
            fragment not in field_name
            for field_name in field_names
            for fragment in forbidden_fragments
        )


def test_openapi_examples_cover_all_supported_formats():
    client = contract_client(
        principal=Principal(
            sub="w9-admin-01",
            role="ADMIN",
        )
    )

    schema = client.app.openapi()[
        "components"
    ]["schemas"][
        "CreateSchemaConfigurationRequest"
    ]

    formats = {
        example["format"]
        for example in schema["examples"]
    }

    assert formats == {
        "CSV",
        "TSV",
        "JSON",
        "NDJSON",
    }


def test_admin_create_uses_principal_subject():
    client = contract_client(
        principal=Principal(
            sub="w9-admin-01",
            role="ADMIN",
        )
    )

    response = client.post(
        "/api/v1/schema-configurations",
        json=valid_tsv_payload(),
    )

    assert response.status_code == 201
    assert (
        response.json()["created_by"]
        == "w9-admin-01"
    )


def test_create_configuration_emits_audit_event():
    client = contract_client(
        principal=Principal(
            sub="w9-admin-01",
            role="ADMIN",
        )
    )

    with patch(
        "app.api.schema_configurations_contract."
        "emit_schema_configuration_audit_event"
    ) as emit_audit:
        response = client.post(
            "/api/v1/schema-configurations",
            json=valid_tsv_payload(),
        )

    assert response.status_code == 201

    event = emit_audit.call_args.kwargs

    assert event["action"] == (
        SCHEMA_CONFIGURATION_CREATED
    )
    assert event["actor"] == "w9-admin-01"
    assert event["configuration_id"] == (
        CONFIGURATION_ID
    )
    assert event["event_details"] == {
        "configuration_name": (
            "clinical-sample-schema"
        ),
        "source_format": "TSV",
    }


def test_create_version_emits_audit_event():
    client = contract_client(
        principal=Principal(
            sub="w9-admin-01",
            role="ADMIN",
        )
    )

    with patch(
        "app.api.schema_configurations_contract."
        "emit_schema_configuration_audit_event"
    ) as emit_audit:
        response = client.post(
            (
                "/api/v1/schema-configurations/"
                f"{CONFIGURATION_ID}/versions"
            ),
            json=version_payload(),
        )

    assert response.status_code == 201

    event = emit_audit.call_args.kwargs

    assert event["action"] == (
        SCHEMA_CONFIGURATION_VERSION_CREATED
    )
    assert event["actor"] == "w9-admin-01"
    assert event["configuration_id"] == (
        CONFIGURATION_ID
    )
    assert event[
        "configuration_version_id"
    ] == VERSION_ID
    assert event["event_details"] == {
        "source_format": "TSV",
    }


def test_validate_sample_emits_audit_event():
    client = contract_client(
        principal=Principal(
            sub="w9-admin-01",
            role="ADMIN",
        )
    )

    with patch(
        "app.api.schema_configurations_contract."
        "emit_schema_configuration_audit_event"
    ) as emit_audit:
        response = client.post(
            (
                "/api/v1/schema-configurations/"
                f"{CONFIGURATION_ID}/validate-sample"
            ),
            json={
                "records": [
                    {
                        "sample_id": "sample-001"
                    }
                ]
            },
        )

    assert response.status_code == 200

    event = emit_audit.call_args.kwargs

    assert event["action"] == (
        SCHEMA_CONFIGURATION_SAMPLE_VALIDATED
    )
    assert event["actor"] == "w9-admin-01"
    assert event["configuration_id"] == (
        CONFIGURATION_ID
    )
    assert event["event_details"] == {
        "valid": True,
        "accepted_records": 1,
        "rejected_records": 0,
    }


@pytest.mark.parametrize(
    ("operation", "expected_active", "action"),
    [
        (
            "activate",
            True,
            SCHEMA_CONFIGURATION_ACTIVATED,
        ),
        (
            "deactivate",
            False,
            SCHEMA_CONFIGURATION_DEACTIVATED,
        ),
    ],
)
def test_admin_can_change_configuration_lifecycle(
    operation,
    expected_active,
    action,
):
    client = contract_client(
        principal=Principal(
            sub="w9-admin-01",
            role="ADMIN",
        )
    )

    with patch(
        "app.api.schema_configurations_contract."
        "emit_schema_configuration_audit_event"
    ) as emit_audit:
        response = client.post(

                "/api/v1/schema-configurations/"
                f"{CONFIGURATION_ID}/{operation}"

        )

    assert response.status_code == 200
    assert response.json()["is_active"] is (
        expected_active
    )

    event = emit_audit.call_args.kwargs

    assert event["action"] == action
    assert event["actor"] == "w9-admin-01"
    assert event["configuration_id"] == (
        CONFIGURATION_ID
    )
    assert event[
        "configuration_version_id"
    ] == VERSION_ID
    assert event["event_details"] == {
        "is_active": expected_active,
    }


@pytest.mark.parametrize(
    "operation",
    [
        "activate",
        "deactivate",
    ],
)
def test_viewer_cannot_change_configuration_lifecycle(
    operation,
):
    client = contract_client(
        principal=Principal(
            sub="w9-viewer-01",
            role="VIEWER",
        )
    )

    response = client.post(

            "/api/v1/schema-configurations/"
            f"{CONFIGURATION_ID}/{operation}"

    )

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Insufficient permissions"
    }
