"""Contract tests for W10-SRE-01 target-profile API."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.files import (
    get_target_profile_upload_reader,
)
from app.api.target_profiles import (
    get_target_profile_principal,
    get_target_profile_reader,
    get_target_record_reader,
    router,
)
from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.main import app as production_app
from app.schemas.target_profile import (
    TargetFieldDefinition,
    TargetProfile,
    TargetProfileVersion,
    TypedTargetRecord,
    UploadTargetProfileSelectionRequest,
)
from app.services.target_profile_contract import (
    TargetProfileInactiveError,
    TargetProfileNotFoundError,
)
from app.services.typed_batch_writer_contract import (
    TypedBatchRecord,
)

PROFILE_ID = UUID(
    "11111111-1111-1111-1111-111111111111"
)
VERSION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)
SCHEMA_VERSION_ID = UUID(
    "44444444-4444-4444-4444-444444444444"
)
JOB_ID = UUID(
    "33333333-3333-3333-3333-333333333333"
)
CREATED_AT = datetime(
    2026,
    10,
    8,
    0,
    0,
    tzinfo=UTC,
)


def profile_resource() -> TargetProfile:
    return TargetProfile(
        id=PROFILE_ID,
        name="sample-observation",
        description="Reference target profile",
        active_version_id=VERSION_ID,
        is_active=True,
        created_by="week10-admin",
        created_at=CREATED_AT,
    )


def version_resource() -> TargetProfileVersion:
    return TargetProfileVersion(
        id=VERSION_ID,
        profile_id=PROFILE_ID,
        version=1,
        fields=[
            {
                "name": "sample_id",
                "description": "Stable sample identifier",
                "data_type": "string",
                "required": True,
                "nullable": False,
            },
            {
                "name": "subject_age",
                "description": "Age in years",
                "data_type": "integer",
                "required": False,
                "nullable": True,
            },
        ],
        mappings=[
            {
                "source_field": "sample_code",
                "target_field": "sample_id",
                "transformations": [
                    "trim_whitespace"
                ],
            },
            {
                "source_field": "source_age",
                "target_field": "subject_age",
                "transformations": [
                    "string_to_integer"
                ],
            },
        ],
        is_active=True,
        created_by="week10-admin",
        created_at=CREATED_AT,
    )


def record_resource() -> TypedTargetRecord:
    return TypedTargetRecord(
        job_id=JOB_ID,
        source_record_number=1,
        source_line=2,
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        target_profile_version_id=VERSION_ID,
        values={
            "sample_id": "S-001",
            "subject_age": 21,
        },
        created_at=CREATED_AT,
    )


class FakeTargetProfileReader:
    def __init__(
        self,
        *,
        visible: bool = True,
    ) -> None:
        self.visible = visible

    def list_accessible_profiles(
        self,
        principal_sub: str,
    ) -> list[TargetProfile]:
        if not self.visible:
            return []
        return [profile_resource()]

    def get_profile(
        self,
        principal_sub: str,
        profile_id: UUID,
    ) -> TargetProfile | None:
        if (
            not self.visible
            or profile_id != PROFILE_ID
        ):
            return None
        return profile_resource()

    def list_profile_versions(
        self,
        principal_sub: str,
        profile_id: UUID,
    ) -> list[TargetProfileVersion] | None:
        if (
            not self.visible
            or profile_id != PROFILE_ID
        ):
            return None
        return [version_resource()]

    def resolve_active_version_for_upload(
        self,
        principal_sub: str,
        target_profile_version_id: UUID,
    ) -> TargetProfileVersion:
        return version_resource()


class MissingUploadTargetProfileReader(
    FakeTargetProfileReader
):
    def resolve_active_version_for_upload(
        self,
        principal_sub: str,
        target_profile_version_id: UUID,
    ) -> TargetProfileVersion:
        raise TargetProfileNotFoundError(
            "Target profile not found"
        )


class InactiveUploadTargetProfileReader(
    FakeTargetProfileReader
):
    def resolve_active_version_for_upload(
        self,
        principal_sub: str,
        target_profile_version_id: UUID,
    ) -> TargetProfileVersion:
        raise TargetProfileInactiveError(
            "Target profile is inactive"
        )



class FakeTargetRecordReader:
    def __init__(self, *, visible: bool = True) -> None:
        self.visible = visible
        self.calls = []

    def get_page(
        self,
        principal: Principal,
        job_id: UUID | str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> dict:
        self.calls.append((principal, job_id, limit, offset))
        if not self.visible or job_id != JOB_ID:
            raise HTTPException(
                status_code=404,
                detail="Ingestion job not found",
            )

        records = [record_resource()]
        return {
            "job_id": job_id,
            "total": len(records),
            "limit": limit,
            "offset": offset,
            "records": records[offset:offset + limit],
        }


def contract_client(
    *,
    principal: Principal | None,
    profile_reader: FakeTargetProfileReader | None = None,
    record_reader: FakeTargetRecordReader | None = None,
) -> TestClient:
    app = FastAPI()
    app.include_router(router)

    if principal is not None:
        app.dependency_overrides[
            get_target_profile_principal
        ] = lambda: principal

    app.dependency_overrides[
        get_target_profile_reader
    ] = lambda: (
        profile_reader
        or FakeTargetProfileReader()
    )
    app.dependency_overrides[
        get_target_record_reader
    ] = lambda: (
        record_reader
        or FakeTargetRecordReader()
    )

    return TestClient(app)


def test_upload_selection_contract_accepts_optional_uuid():
    request = UploadTargetProfileSelectionRequest(
        target_profile_version_id=VERSION_ID
    )

    assert request.target_profile_version_id == VERSION_ID


def test_typed_target_record_aligns_with_typed_batch_record():
    batch_record = TypedBatchRecord(
        source_record_number=1,
        source_line=2,
        values={
            "sample_id": "S-001",
            "subject_age": 21,
        },
    )

    response_record = TypedTargetRecord(
        job_id=JOB_ID,
        source_record_number=(
            batch_record.source_record_number
        ),
        source_line=batch_record.source_line,
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        target_profile_version_id=VERSION_ID,
        values=dict(batch_record.values),
        created_at=CREATED_AT,
    )

    assert response_record.source_record_number == 1
    assert response_record.source_line == 2
    assert response_record.values == {
        "sample_id": "S-001",
        "subject_age": 21,
    }


def test_target_field_rejects_required_nullable():
    with pytest.raises(
        ValidationError,
        match=(
            "required target field "
            "cannot be nullable"
        ),
    ):
        TargetFieldDefinition(
            name="sample_id",
            data_type="string",
            required=True,
            nullable=True,
        )


def test_target_profile_version_is_immutable():
    version = version_resource()

    with pytest.raises(
        ValidationError,
        match="frozen",
    ):
        version.version = 2


def test_mapping_cannot_reference_unapproved_target():
    with pytest.raises(
        ValidationError,
        match="approved target fields",
    ):
        TargetProfileVersion(
            id=VERSION_ID,
            profile_id=PROFILE_ID,
            version=1,
            fields=[
                {
                    "name": "sample_id",
                    "data_type": "string",
                    "required": True,
                    "nullable": False,
                }
            ],
            mappings=[
                {
                    "source_field": "arbitrary",
                    "target_field": "raw_table_name",
                }
            ],
            is_active=True,
            created_by="week10-admin",
            created_at=CREATED_AT,
        )


@pytest.mark.parametrize(
    "role",
    ["ADMIN", "VIEWER"],
)
def test_authenticated_roles_can_list_profiles(
    role,
):
    client = contract_client(
        principal=Principal(
            sub=f"week10-{role.lower()}",
            role=role,
        )
    )

    response = client.get(
        "/api/v1/target-profiles"
    )

    assert response.status_code == 200
    assert response.json()["profiles"][0][
        "id"
    ] == str(PROFILE_ID)


def test_missing_authentication_returns_401():
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[
        get_target_profile_reader
    ] = FakeTargetProfileReader

    response = TestClient(app).get(
        "/api/v1/target-profiles"
    )

    assert response.status_code == 401


def test_inaccessible_profile_returns_404():
    client = contract_client(
        principal=Principal(
            sub="week10-viewer",
            role="VIEWER",
        ),
        profile_reader=FakeTargetProfileReader(
            visible=False
        ),
    )

    response = client.get(
        f"/api/v1/target-profiles/{PROFILE_ID}"
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Target profile not found"
    }


def test_versions_endpoint_returns_immutable_versions():
    client = contract_client(
        principal=Principal(
            sub="week10-admin",
            role="ADMIN",
        )
    )

    response = client.get(
        "/api/v1/target-profiles/"
        f"{PROFILE_ID}/versions"
    )

    assert response.status_code == 200
    assert response.json()["versions"][0][
        "id"
    ] == str(VERSION_ID)


def test_target_records_endpoint_returns_typed_values():
    client = contract_client(
        principal=Principal(
            sub="week10-viewer",
            role="VIEWER",
        )
    )

    response = client.get(
        "/api/v1/ingestions/"
        f"{JOB_ID}/target-records"
    )

    assert response.status_code == 200
    record = response.json()["records"][0]
    assert record["schema_configuration_version_id"] == str(
        SCHEMA_VERSION_ID
    )
    assert record["target_profile_version_id"] == str(
        VERSION_ID
    )
    assert record["source_line"] == 2
    assert record["values"] == {
        "sample_id": "S-001",
        "subject_age": 21,
    }


def test_inaccessible_job_target_records_return_404():
    client = contract_client(
        principal=Principal(
            sub="week10-viewer",
            role="VIEWER",
        ),
        record_reader=FakeTargetRecordReader(
            visible=False
        ),
    )

    response = client.get(
        "/api/v1/ingestions/"
        f"{JOB_ID}/target-records"
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Ingestion job not found"
    }


def test_openapi_documents_target_profile_routes():
    client = contract_client(
        principal=Principal(
            sub="week10-admin",
            role="ADMIN",
        )
    )

    openapi = client.get(
        "/openapi.json"
    ).json()

    assert "/api/v1/target-profiles" in (
        openapi["paths"]
    )
    assert (
        "/api/v1/target-profiles/{profile_id}"
        in openapi["paths"]
    )
    assert (
        "/api/v1/target-profiles/{profile_id}/versions"
        in openapi["paths"]
    )
    assert (
        "/api/v1/ingestions/{job_id}/target-records"
        in openapi["paths"]
    )


def test_production_openapi_documents_upload_target_profile_field():
    openapi = TestClient(
        production_app
    ).get(
        "/openapi.json"
    ).json()

    request_schema = openapi["paths"][
        "/api/files/upload"
    ]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]["schema"]
    schema_name = request_schema["$ref"].split(
        "/"
    )[-1]
    properties = openapi["components"][
        "schemas"
    ][schema_name]["properties"]

    assert (
        "target_profile_version_id"
        in properties
    )


def _post_target_profile_upload(
    reader,
):
    production_app.dependency_overrides[
        get_target_profile_upload_reader
    ] = lambda: reader
    production_app.dependency_overrides[
        get_current_principal
    ] = lambda: Principal(
        sub="week10-admin",
        role="ADMIN",
    )

    try:
        return TestClient(
            production_app
        ).post(
            "/api/files/upload",
            headers={
                "Authorization": (
                    "Bearer admin-local-test-token"
                )
            },
            data={
                "target_profile_version_id": str(
                    VERSION_ID
                )
            },
            files={
                "file": (
                    "week10.csv",
                    b"sample_id\nS-001\n",
                    "text/csv",
                )
            },
        )
    finally:
        production_app.dependency_overrides.pop(
            get_target_profile_upload_reader,
            None,
        )
        production_app.dependency_overrides.pop(
            get_current_principal,
            None,
        )


def test_upload_target_profile_missing_returns_404():
    response = _post_target_profile_upload(
        MissingUploadTargetProfileReader()
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Target profile not found"
    }


def test_upload_target_profile_inactive_returns_409():
    response = _post_target_profile_upload(
        InactiveUploadTargetProfileReader()
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Target profile is inactive"
    }


def test_active_selection_waits_for_job_persistence():
    response = _post_target_profile_upload(
        FakeTargetProfileReader()
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": (
            "Target profile job persistence is unavailable"
        )
    }


def test_unintegrated_upload_selection_fails_safely():
    production_app.dependency_overrides[
        get_current_principal
    ] = lambda: Principal(
        sub="week10-admin",
        role="ADMIN",
    )

    try:
        response = TestClient(
            production_app
        ).post(
            "/api/files/upload",
            data={
                "target_profile_version_id": str(
                    VERSION_ID
                )
            },
            files={
                "file": (
                    "week10.csv",
                    b"sample_id\nS-001\n",
                    "text/csv",
                )
            },
        )
    finally:
        production_app.dependency_overrides.pop(
            get_current_principal,
            None,
        )

    assert response.status_code == 503
    assert response.json() == {
        "detail": (
            "Target profile persistence is unavailable"
        )
    }


def test_unintegrated_repository_fails_safely():
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[
        get_target_profile_principal
    ] = lambda: Principal(
        sub="week10-admin",
        role="ADMIN",
    )

    response = TestClient(app).get(
        "/api/v1/target-profiles"
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": (
            "Target profile repository is unavailable"
        )
    }


def test_target_records_forward_verified_principal_and_pagination():
    principal = Principal(sub="week11-viewer", role="VIEWER")
    reader = FakeTargetRecordReader()
    client = contract_client(
        principal=principal,
        record_reader=reader,
    )

    response = client.get(
        f"/api/v1/ingestions/{JOB_ID}/target-records",
        params={"limit": 7, "offset": 1},
    )

    assert response.status_code == 200
    assert reader.calls == [(principal, JOB_ID, 7, 1)]
    assert response.json()["total"] == 1
    assert response.json()["records"] == []


@pytest.mark.parametrize(
    "parameters",
    [
        {"limit": 0},
        {"limit": 201},
        {"offset": -1},
    ],
)
def test_invalid_target_record_pagination_never_calls_reader(parameters):
    reader = FakeTargetRecordReader()
    client = contract_client(
        principal=Principal(sub="week11-viewer", role="VIEWER"),
        record_reader=reader,
    )

    response = client.get(
        f"/api/v1/ingestions/{JOB_ID}/target-records",
        params=parameters,
    )

    assert response.status_code == 422
    assert reader.calls == []
