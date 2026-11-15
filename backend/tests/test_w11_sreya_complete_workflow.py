"""Week 11 Sreya workflow regression tests."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.target_profiles import (
    get_target_profile_principal,
    get_target_record_reader,
    router,
)
from app.auth.authorization_contract import Principal
from app.schemas.target_profile import TypedTargetRecord

JOB_ID = UUID("33333333-3333-3333-3333-333333333333")
SCHEMA_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
PROFILE_VERSION_ID = UUID("22222222-2222-2222-2222-222222222222")
CREATED_AT = datetime(2026, 10, 26, tzinfo=UTC)


class MultiRecordReader:
    def list_job_target_records(
        self,
        principal_sub: str,
        job_id: UUID,
    ) -> list[TypedTargetRecord] | None:
        if job_id != JOB_ID:
            return None

        return [
            TypedTargetRecord(
                job_id=JOB_ID,
                source_record_number=index,
                source_line=index + 1,
                schema_configuration_version_id=SCHEMA_VERSION_ID,
                target_profile_version_id=PROFILE_VERSION_ID,
                values={"sample_id": f"S-{index:03d}"},
                created_at=CREATED_AT,
            )
            for index in range(1, 4)
        ]


    def get_page(self, principal, job_id, *, limit=20, offset=0):
        from fastapi import HTTPException

        records = self.list_job_target_records(principal.sub, job_id)
        if records is None:
            raise HTTPException(
                status_code=404,
                detail="Ingestion job not found",
            )

        return {
            "job_id": job_id,
            "total": len(records),
            "limit": limit,
            "offset": offset,
            "records": records[offset:offset + limit],
        }


def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[
        get_target_profile_principal
    ] = lambda: Principal(
        sub="week11-viewer",
        role="VIEWER",
    )
    app.dependency_overrides[
        get_target_record_reader
    ] = MultiRecordReader
    return TestClient(app)


def test_typed_result_endpoint_is_paginated():
    response = client().get(
        f"/api/v1/ingestions/{JOB_ID}/target-records",
        params={"limit": 1, "offset": 1},
    )

    assert response.status_code == 200
    payload = response.json()

    assert payload["total"] == 3
    assert payload["limit"] == 1
    assert payload["offset"] == 1
    assert len(payload["records"]) == 1
    assert payload["records"][0]["source_record_number"] == 2


def test_typed_result_endpoint_rejects_invalid_pagination():
    response = client().get(
        f"/api/v1/ingestions/{JOB_ID}/target-records",
        params={"limit": 0},
    )

    assert response.status_code == 422


def test_workflow_ui_has_login_profile_retry_and_typed_results():
    from app.main import app as production_app

    response = TestClient(production_app).get("/")

    assert response.status_code == 200
    html = response.text

    assert 'id="login-form"' in html
    assert 'id="logout-button"' in html
    assert 'id="target-profile-select"' in html
    assert 'id="target-profile-version-select"' in html
    assert 'id="retry-button"' in html
    assert 'id="typed-results-panel"' in html
    assert 'id="previous-typed-results-button"' in html
    assert 'id="next-typed-results-button"' in html


def test_workflow_javascript_uses_auth_profile_retry_and_results_apis():
    from app.main import app as production_app

    response = TestClient(production_app).get("/static/app.js")

    assert response.status_code == 200
    javascript = response.text

    assert "/api/auth/login" in javascript
    assert "/api/v1/target-profiles" in javascript
    assert "target_profile_version_id" in javascript
    assert "/target-records?" in javascript
    assert "/retry" in javascript
    assert "sessionStorage" in javascript
    assert "endSession" in javascript
