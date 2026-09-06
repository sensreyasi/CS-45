import pytest
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_demo_ui_is_served():
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "text/html"
    )
    assert "CS-45 Scientific Data Ingestion" in response.text
    assert 'id="upload-form"' in response.text
    assert 'id="result-panel"' in response.text
    assert "/static/styles.css" in response.text
    assert "/static/app.js" in response.text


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
            ".drop-zone",
        ),
        (
            "/static/app.js",
            "javascript",
            "/api/files/upload",
        ),
    ],
)
def test_demo_static_asset_is_served(
    asset_path,
    expected_content_type,
    expected_content,
):
    response = client.get(asset_path)

    assert response.status_code == 200
    assert expected_content_type in response.headers[
        "content-type"
    ]
    assert expected_content in response.text
