import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_demo_ui_is_served():
    response = client.get("/")

    assert response.status_code == 200

    assert response.headers[
        "content-type"
    ].startswith("text/html")

    assert (
        "CS-45 Scientific Data Ingestion"
        in response.text
    )

    assert 'id="upload-form"' in response.text
    assert 'id="result-panel"' in response.text

    assert (
        "/static/styles.css"
        in response.text
    )

    assert (
        "/static/app.js"
        in response.text
    )


def test_demo_ui_has_async_status_controls():
    response = client.get("/")

    assert response.status_code == 200

    assert (
        'id="result-status"'
        in response.text
    )

    assert (
        'id="refresh-status-button"'
        in response.text
    )

    assert (
        'id="metric-total"'
        in response.text
    )

    assert (
        'id="metric-processed"'
        in response.text
    )

    assert (
        'id="metric-accepted"'
        in response.text
    )

    assert (
        'id="metric-rejected"'
        in response.text
    )

    assert (
        'id="metric-errors"'
        in response.text
    )

    assert (
        'id="status-message"'
        in response.text
    )


def test_demo_ui_labels_progress_metrics():
    response = client.get("/")

    assert response.status_code == 200

    assert "Total records" in response.text
    assert "Processed" in response.text
    assert "Accepted" in response.text
    assert "Rejected" in response.text

    assert (
        "Validation errors"
        in response.text
    )


def test_demo_ui_has_rejection_controls():
    response = client.get("/")

    assert response.status_code == 200

    assert (
        'id="rejection-panel"'
        in response.text
    )

    assert (
        'id="rejection-table-body"'
        in response.text
    )

    assert (
        'id="previous-rejections-button"'
        in response.text
    )

    assert (
        'id="next-rejections-button"'
        in response.text
    )

    assert (
        'id="rejection-page-status"'
        in response.text
    )


def test_demo_ui_supports_csv_json_and_ndjson():
    html_response = client.get("/")
    javascript_response = client.get(
        "/static/app.js"
    )

    assert html_response.status_code == 200

    assert (
        javascript_response.status_code
        == 200
    )

    assert (
        'accept=".csv,.json,.ndjson,'
        in html_response.text
    )

    assert (
        "Choose a CSV, JSON or NDJSON file"
        in html_response.text
    )

    assert (
        '".csv"'
        in javascript_response.text
    )

    assert (
        '".json"'
        in javascript_response.text
    )

    assert (
        '".ndjson"'
        in javascript_response.text
    )

    assert (
        "SUPPORTED_EXTENSIONS"
        in javascript_response.text
    )


def test_demo_javascript_uses_async_ingestion_apis():
    response = client.get(
        "/static/app.js"
    )

    assert response.status_code == 200

    assert (
        "/api/files/upload"
        in response.text
    )

    assert (
        "/api/v1/ingestions/"
        in response.text
    )

    assert (
        "/rejections?"
        in response.text
    )

    assert (
        "refreshJobStatus"
        in response.text
    )

    assert (
        "loadRejections"
        in response.text
    )


def test_demo_javascript_uses_progress_fields():
    response = client.get(
        "/static/app.js"
    )

    assert response.status_code == 200

    assert (
        "payload.total_records"
        in response.text
    )

    assert (
        "payload.processed_records"
        in response.text
    )

    assert (
        "payload.accepted_records"
        in response.text
    )

    assert (
        "payload.rejected_records"
        in response.text
    )

    assert (
        "payload.error_count"
        in response.text
    )


def test_demo_javascript_handles_completed_with_errors():
    response = client.get(
        "/static/app.js"
    )

    assert response.status_code == 200

    assert (
        "completed_with_errors"
        in response.text
    )

    assert (
        "Completed with errors"
        in response.text
    )

    assert (
        "Ingestion completed with rejected records."
        in response.text
    )

def test_demo_javascript_restores_duplicate_job_status():
    response = client.get(
        "/static/app.js"
    )

    assert response.status_code == 200

    javascript = response.text

    assert "payload.message" in javascript
    assert "returnedStatus" in javascript
    assert '"completed"' in javascript

    assert (
        '"completed_with_errors"'
        in javascript
    )

    assert (
        "await refreshJobStatus()"
        in javascript
    )

    assert (
        (
            "The file was accepted and the "
            "ingestion job was queued."
        )
        not in javascript
    )

@pytest.mark.parametrize(
    (
        "asset_path",
        "expected_content_type",
        "expected_content",
    ),
    [
        (
            "/static/styles.css",
            "text/css",
            ".rejection-table",
        ),
        (
            "/static/app.js",
            "javascript",
            "REJECTION_PAGE_SIZE",
        ),
    ],
)
def test_demo_static_asset_is_served(
    asset_path,
    expected_content_type,
    expected_content,
):
    response = client.get(
        asset_path
    )

    assert response.status_code == 200

    assert (
        expected_content_type
        in response.headers[
            "content-type"
        ]
    )

    assert (
        expected_content
        in response.text
    )

def test_demo_ui_has_access_token_control():
    response = client.get("/")

    assert response.status_code == 200
    assert (
        'id="api-access-token"'
        in response.text
    )
    assert (
        'type="password"'
        in response.text
    )
    assert (
        "The token is not saved."
        in response.text
    )


def test_demo_javascript_sends_bearer_token():
    response = client.get(
        "/static/app.js"
    )

    assert response.status_code == 200

    javascript = response.text

    assert (
        "browserApiHeaders"
        in javascript
    )
    assert (
        "headers.Authorization"
        in javascript
    )
    assert (
        "`Bearer ${token}`"
        in javascript
    )

    # Upload, status and rejection requests.
    assert (
        javascript.count(
            "headers: browserApiHeaders()"
        )
        == 3
    )
